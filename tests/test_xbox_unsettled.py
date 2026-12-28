"""A send to the Xbox cloud that stops part way: an answer that never came, or some saves sent and others not. The edits
have to survive, what landed has to be recognised, and a save changed by anything else must still be refused."""
import io
import json
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import nodescript
import test_xbox_cloud as TX
from test_xboxsave import KEYS, template
from xbox_cloud import errors, uploads
from xbox_cloud.common import ToolError, write_bytes
from xbox_cloud.controller import UNSETTLED, Controller

app, X = TX.app, TX.X


def lost(kind='timeout'):
    return errors.NetFailure(kind, 'UpdateSavedGame', 'test', 1)


class Unsettled(unittest.TestCase):
    setUp, tearDown = TX.CloudRoundTrips.setUp, TX.CloudRoundTrips.tearDown

    def edit(self, *cash):
        self.c.download()
        for save, value in zip(self.c.saves, cash):
            raw = X.encode(TX.story_jsav(value), template(X.XBOX, slot=save['slot'], percent=save['percent']), KEYS)
            (self.c.batch / save['dataPath']).write_bytes(raw)
        return [s['container'] for s in self.c.saves[:len(cash)]]

    def cash(self, name):
        manifest, _ = self.c.storage.manifest(name)
        atom = next(a['atom'] for a in manifest['atoms'] if a['name'] == X.BLOB_DATA)
        jsav, _ = X.decode(self.c.storage.download(atom), KEYS)
        return app.money.scan(jsav)['items'][0]['value']

    def fail_second_update(self):
        real, calls = self.c.storage.update, []

        def update(*args):
            calls.append(1)
            if len(calls) == 2:
                raise lost('unreachable')
            real(*args)
        with patch.object(self.c.storage, 'update', update), patch.object(uploads, 'LANDED_WAITS', (0,)):
            with self.assertRaises(errors.NetFailure):
                self.c.upload()

    def lose_everything_after_update(self):
        """The update lands, and from then on nothing answers."""
        real, manifest = self.c.storage.update, self.c.storage.manifest

        def gone(*args):
            raise lost()

        def update(*args):
            real(*args)
            self.c.storage.manifest = gone
            raise lost()
        with patch.object(self.c.storage, 'update', update), patch.object(uploads, 'LANDED_WAITS', (0,)):
            with self.assertRaises(errors.NetFailure):
                self.c.upload()
        self.c.storage.manifest = manifest

    def test_update_that_landed_without_an_answer_is_a_verified_send(self):
        name, = self.edit(20)
        real = self.c.storage.update

        def update(*args):
            real(*args)
            raise lost()
        with patch.object(self.c.storage, 'update', update):
            self.c.upload()
        self.assertEqual(self.c.transfer['status'], 'verified')
        self.assertEqual((self.c.storage.writes, self.cash(name), self.c.pending()), ([name], 20, []))

    def test_update_that_never_landed_still_fails_and_can_be_sent_again(self):
        name, = self.edit(20)
        with patch.object(self.c.storage, 'update', side_effect=lost()), patch.object(uploads, 'LANDED_WAITS', (0,)):
            with self.assertRaises(errors.NetFailure):
                self.c.upload()
        self.assertEqual((self.c.storage.writes, self.cash(name)), ([], 12))
        self.c.upload()
        self.assertEqual((self.c.storage.writes, self.cash(name)), ([name], 20))

    def test_refused_update_is_not_looked_up(self):
        self.edit(20)
        refusal = TX.transport.ServiceError('UpdateSavedGame', 412)
        with patch.object(self.c.storage, 'update', side_effect=refusal), patch.object(uploads, 'landed') as landed:
            with self.assertRaises(ToolError):
                self.c.upload()
        landed.assert_not_called()

    def test_second_save_is_sent_after_a_half_done_send(self):
        first, second = self.edit(20, 21)
        self.fail_second_update()
        self.assertEqual((self.cash(first), self.cash(second)), (20, 12))
        self.c.upload()
        self.assertEqual((self.cash(first), self.cash(second)), (20, 21))
        self.assertEqual(self.c.storage.writes, [first, second])        # the first was not written twice
        self.assertEqual(self.c.pending(), [])

    def test_the_rest_is_sent_after_a_restart_too(self):
        first, second = self.edit(20, 21)
        self.fail_second_update()
        storage, self.c.storage = self.c.storage, None
        self.c = Controller(app)
        self.c.storage = storage
        self.c.upload()
        self.assertEqual((self.cash(first), self.cash(second)), (20, 21))

    def test_edits_made_after_the_failed_send_are_kept(self):
        first, second = self.edit(20, 21)
        self.fail_second_update()
        save = self.c.saves[0]
        (self.c.batch / save['dataPath']).write_bytes(
            X.encode(TX.story_jsav(30), template(X.XBOX, slot=save['slot'], percent=save['percent']), KEYS))
        self.c.upload()
        self.assertEqual((self.cash(first), self.cash(second)), (30, 21))

    def test_editor_edits_survive_a_half_done_send(self):
        self.c.download()
        self.c.open_editor()
        for slot in list(app.STATE['slots']):
            item = slot['items'][0]
            app.job_patch(slot['file'], {'money': [{'inv': item['inv'], 'idx': item['idx'], 'value': item['value'], 'newValue': 20}]})
        names = [s['container'] for s in self.c.saves]
        self.fail_second_update()
        self.c.upload()
        self.assertEqual([self.cash(n) for n in names], [20, 20])
        self.assertTrue(self.c.public()['editorActive'])
        self.assertEqual(self.c.pending(), [])

    def test_all_landed_then_try_again_says_sent_without_writing(self):
        name, = self.edit(20)
        self.lose_everything_after_update()
        self.assertEqual(self.c.transfer['status'], 'error')
        self.c.upload()
        self.assertEqual((self.c.transfer['status'], self.c.storage.writes, self.cash(name)), ('verified', [name], 20))
        self.c.upload(restore=True)                     # and the saves from before the send are still there to restore
        self.assertEqual(self.cash(name), 12)

    def test_a_save_the_game_changed_meanwhile_is_still_refused(self):
        first, second = self.edit(20, 21)
        self.fail_second_update()
        self.c.storage.versions[second] += 1
        batch, writes = self.c.batch, list(self.c.storage.writes)
        with self.assertRaisesRegex(ToolError, 'changed since download'):
            self.c.upload()
        self.assertEqual((self.c.storage.writes, self.c.batch), (writes, batch))
        self.assertTrue((batch / UNSETTLED).is_file())
        self.assertIn(second, self.c.pending())         # the edits are still here

    def test_interrupted_write_keeps_the_whole_old_file(self):
        path = self.data / 'save.bin'
        path.write_bytes(b'whole save')
        with patch('xbox_cloud.common.os.fsync', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                write_bytes(path, b'new')
        self.assertEqual(path.read_bytes(), b'whole save')
        self.assertEqual([p.name for p in self.data.glob('save.bin*')], ['save.bin'])

    def test_an_edit_made_on_a_mac_is_sent_from_windows(self):
        """Any computer opens an Xbox download, edits it and gives its Xbox files (none of this needs Windows); Open a
        save from this computer, on the Windows PC, then takes that zip as it is."""
        name = 'SARC0003,savedGame'
        self.c.download()
        save = next(s for s in self.c.saves if s['container'] == name)
        original = (self.c.batch / save['original']).read_bytes()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            z.writestr('SARC0003/Save Game Data', original)
            z.writestr('SARC0003/Save Game Header', X.save_game_header(original))
        app.platform_open(app.platform_store('my xbox save.zip', buf.getvalue())['id'], 0)
        slot, selection = app.STATE['slots'][0], app.STATE['selectionId']
        item = slot['items'][0]
        app.job_patch(slot['file'], {'money': [{'inv': item['inv'], 'idx': item['idx'], 'value': item['value'], 'newValue': 44}]})
        out = app.platform_export({'selectionId': selection, 'target': 'xbox'})
        path = app.platform_download(out['id'])[0]
        exported = path if isinstance(path, bytes) else Path(path).read_bytes()
        app.close_decrypted(selection)
        self.c.place(app.platform_store(out['name'], exported)['id'], 0, name)
        self.c.upload()
        self.assertEqual((self.cash(name), self.c.transfer['status']), (44, 'verified'))


PAGE = r"""
const handlers = {}, asked = [], sent = [];
globalThis.window = {SGPlatformChoice: {getPlatform: () => 'xbox'}, confirm: t => { asked.push(t); return %(answer)s; }, SGProblem: {card: () => ''}};
globalThis.document = {addEventListener: (k, f) => { handlers[k] = f; }, documentElement: {lang: 'en'}, getElementById: () => null, querySelector: () => null};
%(xb)s
const cloud = {connected: true, batch: 'b1', supported: true, saves: [], keys: true, pending: %(pending)s};
window.SGXboxFlow.bind({refresh() {}, errText: c => c, request: async path => { sent.push(path); return path === '/api/state' ? {xboxCloud: cloud, job: {}} : {}; }});
window.SGXboxFlow.update({xboxCloud: cloud, job: {}});
handlers.click({target: {closest: s => s.includes('data-xbox-action') ? {dataset: {xboxAction: 'download'}, disabled: false} : null},
  preventDefault() {}, stopImmediatePropagation() {}});
setTimeout(() => console.log(JSON.stringify({asked, sent: sent.filter(p => p !== '/api/state')})), 20);
"""


@unittest.skipUnless(shutil.which('node'), 'Node.js is not installed')
class DownloadAsksFirst(unittest.TestCase):
    def click(self, pending, answer):
        xb = (Path(__file__).resolve().parents[1] / 'ui' / 'xbox-download.js').read_text('utf-8')
        out = nodescript.run(['node', '-e', PAGE % {'xb': xb, 'pending': pending, 'answer': answer}], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr[-2000:])
        return json.loads(out.stdout)

    def test_unsent_edits_are_never_left_out_without_a_word(self):
        out = self.click(1, 'false')
        self.assertEqual((len(out['asked']), out['sent']), (1, []))
        self.assertIn('edits you haven’t sent are lost', out['asked'][0])
        self.assertEqual(self.click(1, 'true')['sent'], ['/api/xbox-cloud/download'])

    def test_nothing_unsent_downloads_at_once(self):
        self.assertEqual(self.click(0, 'false'), {'asked': [], 'sent': ['/api/xbox-cloud/download']})


if __name__ == '__main__':
    unittest.main()
