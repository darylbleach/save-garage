# An Xbox save with only a Mac

Save Garage for macOS edits Xbox saves but can't send them: the transfer uses the Xbox app's sign-in, and that is only in
Windows. The way round it is Windows in a virtual machine on the Mac, with Save Garage for Windows inside it. You then
do everything there, and the Mac version isn't needed.

**What is known.** On an Apple silicon Mac the virtual machine runs Windows on ARM. A player sent a save from a
Windows on ARM laptop to an Xbox and loaded it ([#187](https://github.com/NotHGM/save-garage/issues/187)). Nobody has
reported doing it from a virtual machine on a Mac, and some people have had trouble signing in to the Xbox app in one. So
check the sign-in (step 4) before you pay for anything. On an Intel Mac the virtual machine runs the same Windows as
most PCs.

1. Install [Parallels Desktop](https://www.parallels.com/products/desktop/download/), which has a free trial, and let it
   install Windows 11. Microsoft names it as an authorised way to run Windows 11 on Apple silicon Macs.
2. In Windows, run Windows Update until nothing is left. **Settings, System, About** must say version 24H2 or newer.
3. In the Microsoft Store, update everything, then install the **Xbox** app.
4. Open the Xbox app and sign in with the account you play GTA VI on. If this fails, stop here: Save Garage can't work
   without it.
5. Install Save Garage with `SaveGarage-<version>-windows-x64-setup.exe`. Use the installer, not the zip: a zip opened
   from the Mac's Downloads folder runs from a shared folder instead of the Windows disk.
6. On the Xbox, save, close GTA VI and wait a minute.
7. In Save Garage choose **Xbox Series X|S**, then **Check Xbox account**, **Use this account** and **Download saves**.
   This only reads. If it lists your saves, the hard part works.
8. Choose **Save timestamped backup** and pick a folder on the Mac, so a copy exists outside the virtual machine.
9. For the first try, change one small thing in a save you can spare, such as a little cash. **Send to Xbox**, start
   GTA VI, load it and check. Before you delete the virtual machine, keep the backup from step 8.

Someone else's PC, or a rented one, also works, but you sign in to your Microsoft account on a machine other people
control, and Save Garage leaves copies of your saves there.
