# Gentoo EAC v2 (Fortnite)

[English](README.md) | **Bahasa Indonesia**

Tutorial Gentoo untuk menjalankan Fortnite dengan cara yang, untuk saat ini, memenuhi persyaratan Easy Anti-Cheat Linux v2 (EAC v2), termasuk pada OpenRC dan dengan kartu grafis NVIDIA.

Panduan ini beserta skripnya menambahkan satu entri *boot* kedua pada instalasi Gentoo yang sudah ada. Entri tersebut menjalankan sistem Gentoo yang sama dengan pengelola *boot*, kernel, dan modul NVIDIA bertanda tangan yang diterbitkan CachyOS untuk Easy Anti-Cheat Linux v2. *Boot* Gentoo yang biasa, kernel, dan pemuat *boot* (*boot loader*) Anda tidak diubah. Pada OpenRC, sebuah adaptor kecil juga menjalankan layanan *anti-cheat* milik Epic, yang semestinya bergantung pada systemd.

Tidak ada yang dipalsukan atau diakali. Gim melihat rantai *boot* asli yang ditandatangani CachyOS, dengan Secure Boot, mode *lockdown* kernel, kewajiban tanda tangan modul, dan IOMMU yang aktif, serta berkomunikasi dengan layanan asli Epic yang tidak dimodifikasi.

> **Status.** Diuji pada satu komputer pada 4 Desember 2026 (perinciannya ada pada bagian "Yang Telah Diuji"). Fortnite berhasil dipasang, dimulai, dan berjalan. Hal lain belum diuji, dan Epic tidak mencantumkan Gentoo sebagai distribusi yang didukung. Frasa "untuk saat ini" bermakna harfiah: susunan ini memenuhi persyaratan EAC v2 pada tanggal tersebut, dan Epic dapat mengubah persyaratan itu kapan saja. Risiko penggunaan ditanggung sendiri.
>
> Skrip dan panduan ini ditulis dengan bantuan model kecerdasan buatan (Claude) dan diuji oleh penulisnya. Bacalah skrip-skrip tersebut sebelum menjalankannya; tiga di antaranya dijalankan sebagai *root*.

Pesan yang ditampilkan skrip, teks pada jendela `gui/eac-gui`, serta berkas `eac-openrc/README.md` dan `gui/README.md` hanya tersedia dalam bahasa Inggris.

## Cara Kerja

EAC v2 memeriksa seluruh rantai *boot*: *firmware* (perangkat tegar) harus mengaktifkan Secure Boot dan memiliki TPM 2.0, sedangkan pengelola *boot*, kernel, dan setiap modul kernel harus ditandatangani dengan kunci yang diakui Epic. Kernel yang Anda bangun sendiri tidak dapat memenuhi syarat itu, bagaimanapun cara Anda menandatanganinya.

CachyOS menerbitkan kernel, modul NVIDIA, dan systemd-boot yang ditandatangani untuk keperluan ini, dan [panduan penyiapan Epic](https://www.easy.ac/support/articles#linux-setup) merujuk ke petunjuk CachyOS. Panduan ini hanya meminjam bagian-bagian bertanda tangan tersebut:

```
firmware (Secure Boot, TPM)
  └─ entri boot "Gentoo EAC"
       └─ systemd-boot, ditandatangani CachyOS
            └─ kernel linux-cachyos-eac, ditandatangani CachyOS
                 ├─ modul NVIDIA, ditandatangani dengan kunci kernel tersebut (jika Anda memakai NVIDIA)
                 └─ sistem Gentoo Anda, tanpa perubahan
```

Initramfs dibuat secara lokal dengan dracut; initramfs bukan bagian dari rantai bertanda tangan.

## Persyaratan

- Gentoo x86-64 dengan glibc yang dijalankan dalam mode UEFI.
- TPM 2.0 dan IOMMU (Intel VT-d atau AMD-Vi) yang diaktifkan pada *firmware*.
- *Firmware* yang memungkinkan penghapusan kunci Secure Boot ("Setup Mode").
- `sys-kernel/dracut` dan `sys-boot/efibootmgr`.
- Partisi sistem EFI dengan ruang kosong 400 MB. Skrip `install-eac-boot` mencarinya di `/boot/efi`, `/efi`, dan `/boot`, menurut urutan itu, lalu menampilkan lokasi yang dipakainya. Jika partisi Anda dikaitkan (*mount*) di lokasi lain, sebutkan lokasinya: `sudo EAC_ESP=/lokasi/Anda ./eac-boot/install-eac-boot`. Pengaturan itu ditulis setelah `sudo`, sebab secara bawaan `sudo` tidak meneruskan pengaturan yang ditulis di depannya. Pemasangan berikutnya dan `eac-check` memakai partisi dari pemasangan terakhir.
- Kartu grafis:
  - **AMD atau Intel:** tidak memerlukan tambahan apa pun. Jalur ini pada skrip belum pernah dijalankan pada perangkat keras nyata.
  - **NVIDIA, seri GTX 16 / RTX 20 atau yang lebih baru:** `x11-drivers/nvidia-drivers` harus sama persis dengan versi yang dipakai CachyOS untuk membangun modulnya. Skrip pengunduh menampilkan kedua versi tersebut.
  - **Kartu NVIDIA yang lebih lama**, yang memerlukan pengandar (*driver*) seri 580, tidak ditangani oleh skrip.
- Sistem init:
  - **OpenRC:** gunakan adaptor di `eac-openrc/`. Program Epic juga memerlukan pustaka bernama `libsystemd.so.0`.
    - **Dengan elogind:** tidak ada lagi yang diperlukan. Pemasang adaptor menautkan pustaka elogind dengan nama tersebut.
    - **Tanpa elogind** (misalnya turnstile dengan seatd): pasang paket yang menyediakan pustaka itu tanpa systemd. Seorang pengguna melaporkan bahwa `libsystemd` dari [benzene-overlay](https://github.com/universebenzene/benzene-overlay) berfungsi ([isu #1](https://github.com/firesand/Gentoo-EAC-v2-Fortnite/issues/1)); *overlay* itu menyebut `sys-libs/libsystemd` miliknya sebagai paket mandiri untuk keperluan tersebut. Hal ini belum dijalankan di sini.
  - **systemd:** adaptor tidak diperlukan. Hal ini belum diuji.

Hanya susunan berikut yang pernah dijalankan di sini: GRUB sebagai pemuat *boot* utama, dracut, OpenRC dengan elogind, dan papan induk ASUS. Bagian "Yang Telah Diuji" juga memuat laporan seorang pengguna dari susunan yang berbeda. Jika systemd-boot sudah menjadi pengelola *boot* utama Anda, folder `loader/` pada partisi EFI dipakai bersama dengan entri yang dibuat di sini, dan skrip tidak menangani keadaan itu.

## Sebelum Memulai

- **Enkripsi diska dan Windows.** Penggantian kunci Secure Boot mengubah hasil pengukuran TPM. BitLocker akan meminta kunci pemulihan, dan volume LUKS yang terikat pada TPM akan meminta frasa sandi. Siapkan keduanya.
- **Daftar pencabutan dikosongkan.** Penghapusan kunci juga menghapus daftar berkas *boot* yang dicabut (`dbx`) pada *firmware*, dan langkah-langkah ini tidak memulihkannya.
- **Gentoo biasa tidak dapat dijalankan selama Secure Boot aktif**, kecuali jika pemuat *boot* dan kernel Anda sendiri ditandatangani dengan kunci Anda sendiri. Nonaktifkan Secure Boot untuk Gentoo biasa, atau tanda tangani keduanya (lihat artikel "Secure Boot" di Wiki Gentoo).
- ***Boot* Fortnite bersifat terkunci.** Hanya modul yang ditandatangani dengan kunci kernel tersebut yang dimuat, sehingga modul yang Anda bangun melalui Portage untuk kernel Anda sendiri tidak tersedia di sana (xpadneo, VirtualBox, v4l2loopback, dan sebagainya). Untuk xpadneo, lihat bagian "Pengendali Xbox dan xpadneo". Hibernasi dan perkakas yang menulis ke register perangkat keras tingkat rendah juga tidak berfungsi.
- **Versi pengandar NVIDIA dikunci** pada versi yang dipakai CachyOS, juga pada *boot* biasa Anda.

## Mengambil Berkas

```bash
git clone https://github.com/firesand/Gentoo-EAC-v2-Fortnite.git
```

```bash
cd Gentoo-EAC-v2-Fortnite
```

## Langkah 1: Layanan *Anti-Cheat* Epic

Semua perintah dijalankan dari folder yang berisi berkas README ini.

Pada **OpenRC**, pasang adaptor terlebih dahulu. Adaptor menyalin beberapa berkas dan, jika elogind terpasang, menautkan pustakanya dengan nama yang diminta program Epic; adaptor tidak menjalankan apa pun.

```bash
sudo ./eac-openrc/install.sh
```

Unduh program penyiapan Epic. Tautannya sama dengan yang tercantum pada panduan penyiapan Epic ("EAC Linux service").

```bash
mkdir -p epic && curl -fL -o epic/easyanticheat_eos_setup https://modules-cdn.eac-prod.on.epicgames.com/service/linux_x64/easyanticheat_eos_setup
```

```bash
chmod +x epic/easyanticheat_eos_setup
```

Jalankan adaptor, lalu jalankan program penyiapan Epic. Dua pengaturan di depan perintah hanya berlaku untuk perintah itu: lokasi pengganti `systemctl` dan lokasi pustaka. Jalankan program melalui `sudo` dari akun Anda sendiri, sebab dengan cara itulah program mengetahui pengguna mana yang harus diberi izin.

```bash
sudo rc-update add easyanticheat_eos default
```

```bash
sudo rc-service easyanticheat_eos start
```

```bash
sudo env PATH=/usr/local/libexec/eac-openrc/bin:/usr/sbin:/usr/bin LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib ./epic/easyanticheat_eos_setup install standalone
```

Program semestinya berakhir dengan pesan "Easy Anti-Cheat is now installed" dan "Authorized user". Selanjutnya, tanyakan kepada program Epic, sebagai pengguna biasa, apakah semuanya sudah siap:

```bash
env PATH=/usr/local/libexec/eac-openrc/bin:$PATH LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib ./epic/easyanticheat_eos_setup verify-installation standalone; echo "exit code: $?"
```

```bash
sudo tail -n 12 /var/log/easyanticheat_eos.log
```

Hasil yang diharapkan adalah `exit code: 0`, dan pada log tertulis "a client connected", "service reported ready", serta "service ended".

**Jika memakai `doas` sebagai pengganti `sudo`.** Program Epic hanya mengenali `sudo` dan `pkexec`. Jika dijalankan melalui `doas`, program berhenti dengan pesan "Unable to infer UID from pkexec/sudo". Sebutkan pengguna Anda dengan `--uid` di akhir perintah (dilaporkan pada [isu #1](https://github.com/firesand/Gentoo-EAC-v2-Fortnite/issues/1), belum dijalankan di sini):

```bash
doas env PATH=/usr/local/libexec/eac-openrc/bin:/usr/sbin:/usr/bin LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib ./epic/easyanticheat_eos_setup install standalone --uid=$(id -u)
```

Skrip pada repositori ini hanya memeriksa apakah dirinya dijalankan sebagai *root*, sehingga `doas` juga dapat menjalankannya. Pengaturan seperti `EAC_ESP` kemudian ditulis setelah `env`: `doas env EAC_ESP=/lokasi/Anda ./eac-boot/install-eac-boot`.

Pada **systemd**, lewati adaptor dan jalankan langsung `sudo ./epic/easyanticheat_eos_setup install standalone`.

## Langkah 2: Perkakas

Pasang perkakas untuk langkah-langkah berikutnya. Pada sistem stabil, paket-paket ini perlu diberi kata kunci (*keyword*) terlebih dahulu.

```bash
printf '%s\n' 'app-crypt/sbctl ~amd64' 'app-crypt/sbsigntools ~amd64' 'app-crypt/tpm2-tools ~amd64' | sudo tee /etc/portage/package.accept_keywords/eac
```

```bash
sudo emerge --ask app-crypt/sbctl app-crypt/sbsigntools app-crypt/tpm2-tools sys-boot/efibootmgr sys-kernel/dracut
```

## Langkah 3: Mengunduh dan Memeriksa Berkas CachyOS

Skrip ini dijalankan sebagai pengguna biasa dan hanya menulis ke dalam `eac-boot/`. Ukuran unduhannya sekitar 160 MB.

```bash
./eac-boot/fetch-cachyos-eac
```

Skrip memeriksa setiap berkas terhadap indeks paket CachyOS, memeriksa sertifikat terhadap sidik jari yang diterbitkan pada [sumber paket CachyOS](https://github.com/CachyOS/CachyOS-PKGBUILDS/tree/master/eac/cachyos-eac-signing-key), dan memeriksa tanda tangan Secure Boot pada kernel dan pengelola *boot*.

CachyOS mencantumkan kernel EAC dalam beberapa repositorinya, dan tidak semua repositori itu menerima hasil pembangunan baru pada waktu yang sama. Skrip membaca repositori generik dan repositori untuk x86-64-v3, lalu mengambil setiap paket dari repositori yang mencantumkan hasil pembangunan terbaru; nama repositori ditampilkan di samping setiap paket. Hanya paket berlabel x86_64 biasa yang diambil, tidak pernah paket yang berlabel khusus untuk prosesor yang lebih baru.

**Khusus NVIDIA.** Jika dua versi NVIDIA yang ditampilkan berbeda, pasang terlebih dahulu versi yang sama persis dengan versi modul sebelum melanjutkan. Setelah itu, cegah Portage memperbarui pengandar melewati versi tersebut (ganti nomor versi dengan yang ditampilkan):

```bash
echo '>x11-drivers/nvidia-drivers-620.85.02' | sudo tee /etc/portage/package.mask/eac-nvidia
```

## Langkah 4: Memasang Berkas *Boot*

Periksa terlebih dahulu. Perintah berikut tidak mengubah apa pun dan menampilkan setiap langkah, termasuk entri *boot* yang akan ditulis.

```bash
./eac-boot/install-eac-boot --dry-run
```

Kemudian, jalankan pemasangannya.

```bash
sudo ./eac-boot/install-eac-boot
```

Skrip menyalin modul kernel EAC ke `/usr/lib/modules/`, membuat initramfs dengan dracut (initramfs biasa, juga jika dracut diatur untuk membuat *unified kernel image*), menyalin pengelola *boot*, kernel, dan initramfs ke `EFI/cachyos-eac/` pada partisi EFI, serta membuat entri *firmware* bernama **Gentoo EAC** yang tidak dimasukkan ke dalam urutan *boot*. Opsi kernel pada entri itu adalah opsi Anda saat ini ditambah opsi yang diperiksa EAC. Skrip tidak mengubah pemuat *boot*, kernel, ataupun kunci apa pun milik Anda.

Skrip juga menyimpan salinan kernel bertanda tangan di `/boot` dengan nama yang diabaikan GRUB, dan menulis berkas pengaturan kecil untuk `eclean-kernel` jika perkakas itu terpasang dan belum memiliki berkas pengaturan. Keduanya bertujuan agar perkakas pembersih kernel tidak mengusik kernel EAC. Skrip tidak melakukan keduanya jika partisi EFI berisi *unified kernel image* atau entri *boot* selain entri EAC; lihat bagian "Menjaga agar Tetap Berfungsi".

## Langkah 5: Penyalaan Pertama, Secure Boot Masih Nonaktif

Jalankan entri baru itu satu kali. Perintah berikut mengaturnya hanya untuk penyalaan berikutnya, lalu memulai ulang komputer.

```bash
sudo ./eac-boot/eac-entry reboot
```

Masuklah ke sistem dan jalankan pemeriksaan:

```bash
sudo ./eac-boot/eac-check
```

Semua butir di bawah Kernel, IOMMU, NVIDIA, Installed files, dan Easy Anti-Cheat service semestinya berstatus `[ OK ]`. Kegagalan mengenai Secure Boot dan sertifikat, di bawah Firmware dan Boot chain, memang wajar pada tahap ini. Jika sistem tidak menyala dengan benar, tekan tombol *reset*: Gentoo biasa akan berjalan seperti sebelumnya.

Masukkan entri tersebut ke dalam urutan *boot* di belakang entri biasa Anda agar menu *boot* pada *firmware* menampilkannya. Hal ini diperlukan setelah Secure Boot diaktifkan.

```bash
sudo ./eac-boot/eac-entry add-to-order
```

## Langkah 6: Kunci Secure Boot

Langkah ini mengganti kunci bawaan pabrik dengan tiga kelompok kunci: kunci Anda sendiri, kunci Microsoft, dan sertifikat CachyOS EAC.

1. Pada penyiapan *firmware*, hapus kunci Secure Boot agar *firmware* memasuki Setup Mode, dan biarkan Secure Boot nonaktif. Pada papan induk ASUS yang diuji: **Boot → Secure Boot → Secure Boot Mode: Custom → Key Management → hapus semua variabel Secure Boot**, dengan **OS Type** tetap pada **Other OS**.

2. Setelah kembali ke Linux, pastikan tertulis `Setup Mode: Enabled`:

   ```bash
   sudo sbctl status
   ```

3. Buat kunci Anda dan daftarkan ketiga kelompok kunci. Bentuk perintah ini berlaku untuk papan induk ASUS dan Gigabyte; untuk papan induk lain, panduan CachyOS menganjurkan satu opsi tambahan, lihat [langkah pendaftaran kuncinya](https://wiki.cachyos.org/configuration/easy_anti_cheat/).

   ```bash
   sudo sbctl create-keys
   ```

   ```bash
   sudo sbctl enroll-keys --microsoft --custom
   ```

4. Pastikan `db` memuat `CachyOS EAC CA`, lalu cadangkan `/var/lib/sbctl` ke tempat yang aman.

   ```bash
   sudo sbctl list-enrolled-keys
   ```

5. Aktifkan Secure Boot pada *firmware* (pada papan induk yang diuji: **OS Type → Windows UEFI Mode**), buka menu *boot* pada *firmware*, dan pilih **Gentoo EAC**.

6. Jalankan pemeriksaan sekali lagi:

   ```bash
   sudo ./eac-boot/eac-check
   ```

   Pemeriksaan semestinya berakhir dengan "All checks passed", termasuk "This boot was verified by the CachyOS EAC CA".

Jangan pernah menjalankan `sbctl sign` pada berkas di `EFI/cachyos-eac/`. Tanda tangan kedua membuat EAC menolak berkas itu; `install-eac-boot` mengembalikan berkas aslinya.

## Langkah 7: Peluncur dan Gim

Pada *boot* Gentoo EAC, unduh AppImage Epic Games Launcher untuk Linux dari https://launcher.epicgames.com, jadikan berkas itu dapat dieksekusi, lalu jalankan. Pada OpenRC, tambahkan pengaturan pustaka di depan perintah:

```bash
LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib ./EpicGamesLauncher-x86_64-*.AppImage
```

Pasang Fortnite, lalu jalankan. Pada penyalaan pertama, peluncur menawarkan untuk mengunduh *runtime* Proton miliknya.

Pada pengujian, pengaturan pustaka tersebut digunakan. Belum diketahui apakah peluncur benar-benar memerlukannya.

## Pengendali Xbox dan xpadneo

Jika Anda memakai `games-util/xpadneo`, pengendali Xbox yang terhubung melalui Bluetooth tidak berfungsi pada *boot* Gentoo EAC: pengendali tersambung, tetapi tidak memperoleh pengandar. xpadneo tidak dapat dimuat di sana, sedangkan aturan udev miliknya tetap mengambil pengendali dari pengandar bawaan kernel. Hal yang sama terjadi pada *boot* biasa dengan kernel baru yang xpadneo-nya belum dibangun ulang.

Ganti aturan tersebut dengan versi yang ada di `gamepad/`. Isinya sama, dengan satu syarat tambahan: pengendali hanya diserahkan kepada xpadneo jika pengandar itu sudah dimuat.

```bash
sudo install -m 0644 gamepad/60-xpadneo.rules /etc/udev/rules.d/60-xpadneo.rules
```

```bash
sudo udevadm control --reload
```

Setelah itu, matikan pengendali dan nyalakan kembali.

Sebagai pilihan, biarkan pengandar Xbox bawaan kernel dimuat dengan sendirinya apabila xpadneo tidak tersedia. Tanpa langkah ini, pengendali memakai pengandar generik yang tidak mendukung getaran.

```bash
sudo install -m 0644 gamepad/zz-xbox-fallback.conf /etc/modprobe.d/zz-xbox-fallback.conf
```

Pada komputer yang diuji, pengendali Xbox One S (ID 02FD) tetap dipegang pengandar `microsoft` bawaan kernel dan memperoleh perangkat *joystick* setelah aturan diganti. Langkah pilihan di atas hanya diperiksa melalui simulasi. Fitur tambahan xpadneo, seperti getaran pada pemicu dan informasi daya baterai, tidak tersedia pada *boot* EAC. Pengendali berkabel memakai pengandar `xpad`, yang sudah disertakan dalam kernel EAC.

Berkas di `/etc` menggantikan aturan bawaan paket xpadneo, sehingga perubahan pada aturan itu melalui pembaruan xpadneo tidak berlaku sampai Anda menghapus berkas pengganti tersebut.

## Berpindah di antara Kedua *Boot*

| Tujuan | Secure Boot pada *firmware* | Selanjutnya |
|---|---|---|
| Bermain | Aktif | Pilih **Gentoo EAC** pada menu *boot* *firmware* |
| Gentoo biasa | Nonaktif, kecuali jika rantai *boot* Anda sendiri sudah ditandatangani | Berjalan dengan sendirinya |

## Menjaga agar Tetap Berfungsi

*Boot* Gentoo biasa Anda tidak bergantung pada semua hal ini. Pemuat *boot* dan kernelnya tidak pernah diubah, sehingga Gentoo biasa tetap dapat dijalankan apa pun yang terjadi pada *boot* Fortnite (dengan Secure Boot nonaktif, kecuali jika rantai *boot* Anda sendiri sudah ditandatangani).

- **Kernel Gentoo sendiri:** perbarui seperti biasa. Kernel itu berdampingan dengan kernel EAC dan keduanya tidak saling memengaruhi. Modul NVIDIA untuk kernel Anda sendiri dibangun ulang pada versi pengandar yang dikunci.
- **Pengandar NVIDIA:** versinya tetap pada versi yang dikunci melalui `package.mask`. Sebelum menaikkannya, lihat versi yang dipakai CachyOS dengan `./eac-boot/fetch-cachyos-eac --list`; tambahkan `EAC_NVIDIA_VERSION=x.y.z` di depan perintah untuk menguji versi yang hendak Anda pasang. Naikkan pengandar di Gentoo dan kernel EAC secara bersamaan, jangan hanya salah satunya.
- **Kernel EAC baru dari CachyOS:** Anda hanya memerlukannya jika Epic atau pengandar menuntutnya. Opsi `--list` menunjukkan apakah ada kernel lain yang ditawarkan dan apakah kernel itu cocok dengan sistem ini, tanpa mengubah apa pun. Untuk memasangnya, jalankan `./eac-boot/fetch-cachyos-eac`, `./eac-boot/install-eac-boot --dry-run`, dan `sudo ./eac-boot/install-eac-boot`, lalu jalankan Gentoo EAC dan `sudo ./eac-boot/eac-check`. Pengunduhan berhenti sebelum mengubah apa pun jika versi NVIDIA berbeda. Kedua skrip bekerja di samping berkas yang sedang dipakai: hasil unduhan dibongkar dan diperiksa di `eac-boot/staging.new`, sedangkan skrip pemasang menulis berkas *boot* yang baru di samping berkas lama pada partisi EFI dan memeriksanya di sana, sebelum berkas baru itu menggantikan yang lama. Jika salah satu skrip gagal atau terhenti sebelum titik itu, *boot* Fortnite tetap seperti semula. Yang tersisa hanyalah saat keempat berkas *boot* diganti namanya; `eac-check` menunjukkan apakah kernel, initramfs, dan entri *boot* saling cocok, dan menjalankan skrip pemasang sekali lagi akan membetulkannya.
- **Kembali ke versi sebelumnya:** ketika kernel yang berbeda diunduh, berkas yang semula berada di `eac-boot/staging` dipindahkan ke `eac-boot/staging.previous`. Jika Anda mengunduh dua kali tanpa memasang di antaranya, folder itu tetap menyimpan kernel yang terpasang, sedangkan kernel yang tidak pernah dipasang dibuang. Perintah `sudo EAC_STAGING=eac-boot/staging.previous ./eac-boot/install-eac-boot` memasang kembali kernel yang disimpan itu.
- **Perbaikan:** `sudo ./eac-boot/install-eac-boot` mengembalikan semua berkas *boot* Fortnite dari folder ini, jadi simpanlah folder ini. Jalankan juga perintah itu setelah Anda mengubah opsi kernel atau sistem berkas *root*, karena entri *boot* merupakan salinan yang dibuat pada saat pemasangan.
- **Perkakas pembersih kernel:** berkas kernel EAC berada di partisi EFI, bukan di `/boot`, sehingga `eclean-kernel` akan menganggap modulnya sebagai sisa, dan folder `loader` pada partisi EFI membuat perkakas itu berhenti dengan galat. Skrip `install-eac-boot` mencegah keduanya: skrip menyimpan salinan kernel bertanda tangan sebagai `/boot/bzImage-9999-eac-<versi>`, dan menulis `/etc/xdg/eclean-kernel.rc` berisi `-L std` jika `eclean-kernel` terpasang dan belum memiliki berkas pengaturan. Dengan demikian, kernel EAC dihitung sebagai salah satu kernel yang dipertahankan `eclean-kernel -n`, jadi naikkan angka itu satu tingkat. Pada komputer yang diuji, `eclean-kernel --pretend` kemudian hanya menampilkan kernel Gentoo lama; pembersihan yang sesungguhnya belum pernah dijalankan. Skrip `eac-check` melaporkan apakah perlindungan itu sudah terpasang dan apakah modulnya masih ada.
- **Perkakas pembersih kernel, jika kernel Anda sendiri berupa *unified kernel image*:** jika partisi EFI berisi *unified kernel image* di `EFI/Linux`, atau entri *boot* selain entri EAC di `loader/entries`, `eclean-kernel` sudah membaca kernel dari sana. Dengan `-L std` dan salinan di `/boot`, perkakas itu tidak lagi melihat kernel tersebut dan akan menganggap modulnya sebagai sisa, sehingga `install-eac-boot` tidak mengubah pengaturannya dan tidak menyimpan salinan di `/boot`. Pada sistem seperti itu, tidak ada yang melindungi modul kernel EAC: `eclean-kernel` menghapusnya kecuali jika kernel EAC sedang berjalan, dan `sudo ./eac-boot/install-eac-boot` mengembalikannya. Keadaan ini hanya dicoba dengan `eclean-kernel --pretend` pada folder uji, bukan pada sistem yang sesungguhnya.
- **Pembaruan *firmware*:** pembaruan *firmware* (BIOS) dapat mengembalikan kunci Secure Boot dan entri *boot* ke keadaan awal. Lakukan perbaikan seperti di atas untuk mendapatkan kembali entrinya, lalu ulangi langkah 6 tanpa `sbctl create-keys`, sebab kunci Anda masih tersimpan di `/var/lib/sbctl`.
- **Epic memperbarui layanannya atau mengubah persyaratannya:** `sudo ./eac-boot/eac-check` menampilkan keadaan komputer. Berkas `eac-openrc/README.md` memuat daftar panggilan `systemctl` yang dikenali adaptor; pembaruan layanan Epic mungkin melakukan panggilan lain, dan panggilan itu tercatat pada log sistem dengan label `eac-openrc-systemctl`.

### Jendela untuk Langkah-Langkah Ini (Opsional)

`gui/eac-gui` menampilkan keadaan *boot* Fortnite dalam satu jendela dan menjalankan skrip yang sama untuk Anda:

```bash
./gui/eac-gui
```

- **Yang ditampilkan:** kernel EAC yang sedang berjalan, yang terpasang, yang sudah diunduh, dan yang ditawarkan CachyOS; versi pengandar NVIDIA untuk tiap-tiap kernel itu; entri *boot* pada *firmware* dan urutan *boot*; serta laporan `eac-check`. Baris di bagian atas menyebutkan langkah berikutnya, atau alasan suatu pembaruan harus ditunda.
- **Fungsi tombol:** memeriksa pembaruan (`fetch-cachyos-eac --list`), mengunduh (`fetch-cachyos-eac`), memasang atau memperbaiki (`install-eac-boot`), memulai ulang komputer ke Gentoo EAC (`eac-entry reboot`), dan pemeriksaan lengkap (`eac-check`). Menu **More** berisi pratinjau (`--dry-run`), kembali ke kernel sebelumnya, dan pengujian versi pengandar NVIDIA yang lain. Keluaran setiap perintah ditampilkan dan juga disimpan di `~/.local/state/eac-gui/`.
- **Kata sandi:** program ini berjalan sebagai pengguna biasa. Membukanya dan memeriksa pembaruan tidak meminta apa pun. Pemasangan, mulai ulang, dan pemeriksaan lengkap dijalankan melalui `pkexec`, yang setiap kali meminta kata sandi administrator; untuk itu diperlukan `sys-auth/polkit` dan agen polkit yang sedang berjalan, yang sudah tersedia pada KDE Plasma dan GNOME.
- **Yang diperlukan:** `dev-python/pyqt6` atau `dev-python/pyside`, dengan *flag* USE `gui` dan `widgets`.
- **Menu aplikasi:** `./gui/eac-gui --install-launcher` menambahkannya dengan nama "Gentoo EAC", dan `--remove-launcher` menghapusnya kembali.

Program ini tidak melakukan apa pun di luar yang dilakukan skrip, dan semua perintah pada bagian ini tetap dapat digunakan tanpa program tersebut. Penjelasan lengkapnya, beserta tangkapan layar lain, terdapat dalam [`gui/README.md`](gui/README.md).

![Jendela pada boot Fortnite ketika semuanya sudah mutakhir](gui/screenshots/up-to-date.png)

## Jika Terjadi Masalah

| Yang terlihat | Yang perlu dilakukan |
|---|---|
| Penyiapan Epic: "error while loading shared libraries: libsystemd.so.0" | Program dijalankan tanpa `LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib` |
| `verify-installation` berakhir dengan kode 9 dan pesan "The service did not answer" | Adaptor tidak berjalan: `sudo rc-service easyanticheat_eos start` |
| `verify-installation` berakhir dengan kode 22 | Pengguna Anda belum diberi izin. Jalankan kembali penyiapan Epic melalui `sudo` dari akun Anda sendiri |
| Penyiapan Epic: "Unable to infer UID from pkexec/sudo" | Program dijalankan melalui `doas` atau dari *shell* *root*. Tambahkan `--uid=` beserta nomor pengguna Anda di akhir perintah; lihat akhir langkah 1 |
| Gentoo EAC berhenti saat dinyalakan dengan pesan "VFS: Unable to mount root fs on unknown-block(0,0)" | Salah satu penyebabnya: initramfs pada partisi EFI berupa *unified kernel image*, yang dibuat dracut jika pengaturannya memuat `uefi="yes"`. Jalankan kembali `install-eac-boot`; skrip itu kini meminta dracut membuat initramfs biasa |
| "Secure Boot Violation" saat menjalankan Gentoo biasa | Wajar jika Secure Boot aktif dan pemuat *boot* tidak ditandatangani. Nonaktifkan Secure Boot |
| "Secure Boot Violation" saat menjalankan Gentoo EAC | Kunci tidak didaftarkan sesuai dengan petunjuk. Hapus kunci dan ulangi langkah 6 |
| `eac-check`: modul NVIDIA tidak dimuat | Jalankan `sudo dmesg \| grep -i -E 'nvidia\|module verification'` pada *boot* EAC; pastikan versi pengandar sama |
| `eac-check`: *boot* "also verified by" kunci Anda sendiri | Ada bagian rantai EAC yang ditandatangani dengan kunci Anda. Jalankan kembali `install-eac-boot` |
| Gim menyatakan hanya mengenali kunci distribusi yang didukung | Anda tidak berada pada *boot* Gentoo EAC, atau `eac-check` melaporkan kegagalan |

## Menghapus Pemasangan

1. Pada *firmware*, pulihkan kunci Secure Boot bawaan pabrik dan kembalikan pengaturan Secure Boot seperti semula.
2. Hapus layanan Epic, kemudian adaptornya:

   ```bash
   sudo env PATH=/usr/local/libexec/eac-openrc/bin:/usr/sbin:/usr/bin LD_LIBRARY_PATH=/usr/local/libexec/eac-openrc/lib /usr/local/bin/easyanticheat_eos uninstall standalone
   ```

   ```bash
   sudo ./eac-openrc/uninstall.sh
   ```

3. Hapus entri *firmware*. Perintah `eac-entry show` menampilkan nomornya; gunakan nomor itu sebagai pengganti `XXXX`.

   ```bash
   ./eac-boot/eac-entry show
   ```

   ```bash
   sudo efibootmgr -b XXXX -B
   ```

4. Hapus berkas *boot* dan kernel EAC (sesuaikan `/boot/efi` jika partisi EFI Anda berada di lokasi lain, dan hilangkan perintah `mount` jika partisi itu tidak dikaitkan dalam mode baca-saja).

   ```bash
   sudo mount -o remount,rw /boot/efi && sudo rm -rf /boot/efi/EFI/cachyos-eac /boot/efi/loader/entries/gentoo-eac.conf && sudo mount -o remount,ro /boot/efi
   ```

   ```bash
   sudo rm -rf /usr/lib/modules/*-cachyos-eac /boot/bzImage-9999-eac-* /usr/share/cachyos-eac /var/lib/eac-gentoo
   ```

5. Hapus entri Portage yang Anda tambahkan (`/etc/portage/package.mask/eac-nvidia`, `/etc/portage/package.accept_keywords/eac`), serta `/etc/xdg/eclean-kernel.rc` jika baris pertamanya menyatakan bahwa berkas itu ditambahkan oleh `install-eac-boot`. Jika Anda memasang berkas dari `gamepad/`, hapus juga `/etc/udev/rules.d/60-xpadneo.rules` dan `/etc/modprobe.d/zz-xbox-fallback.conf`. Jika Anda menggunakan jendela, jalankan `./gui/eac-gui --remove-launcher` dan hapus `~/.local/state/eac-gui`.

## Yang Telah Diuji

Satu komputer, pada 4 Desember 2026:

- ASUS ROG MAXIMUS Z790 HERO, Intel Core i9-14900K, NVIDIA GeForce RTX 4090.
- Gentoo dengan OpenRC 0.64.1 dan elogind 255.24, GRUB 2.16 sebagai pemuat *boot* utama, partisi EFI di `/boot/efi`, dracut 112.
- `linux-cachyos-eac` 7.3.7-2 dengan `linux-cachyos-eac-nvidia-open`, serta `x11-drivers/nvidia-drivers` 620.85.02 di Gentoo.
- `sbctl` 0.18, layanan *anti-cheat* Epic 0.1.7, dan Epic Games Launcher 0.127.0 yang mengunduh GE-Proton10-34.

Hasil yang teramati pada komputer tersebut: `eac-check` melaporkan semua pemeriksaan lulus dengan Secure Boot aktif; `verify-installation` milik Epic mengembalikan kode keluar 0 melalui adaptor; pemeriksaan kesiapan *anti-cheat* pada peluncur tidak melaporkan kegagalan; Fortnite dapat dimulai dan berjalan, dan sesinya berakhir dengan kode keluar 0.

Belum diuji: kartu grafis AMD atau Intel, Gentoo berbasis systemd, pemuat *boot* atau susunan partisi EFI lain, papan induk dari produsen lain, pembaruan layanan Epic, dan turnamen (yang menurut Epic tidak didukung di Linux). Pemasangan layanan Epic yang diuji menggunakan versi awal pengganti `systemctl`, yang kemudian diperbaiki; pemasangan baru dengan versi terkini belum dijalankan dari awal sampai akhir. Langkah-langkah pada bagian "Menghapus Pemasangan" belum pernah dijalankan sama sekali, termasuk penghapusan oleh program Epic sendiri melalui pengganti tersebut.

Jendela (`gui/eac-gui`) ditambahkan pada 2026-12-08. Setiap tombol diuji dengan skrip pengganti, baik dengan PyQt6 maupun PySide6. Pada komputer yang diuji, di Plasma 6 dengan Wayland, jendela itu kemudian digunakan untuk pembaruan yang sesungguhnya dari 7.3.7-2 ke 7.3.7-3: pemeriksaan, pengunduhan, dan pemasangan dengan permintaan kata sandi. Setelah komputer dimulai ulang ke 7.3.7-3, pemeriksaan lengkap dari jendela itu melaporkan semua pemeriksaan lulus dengan Secure Boot aktif, dan Fortnite berjalan pada kernel tersebut. Tombol mulai ulang pertama kali digunakan pada 17 Desember 2026, untuk pembaruan ke 7.3.9-1 yang dijelaskan di bawah.

### Laporan Seorang Pengguna

Semua hal berikut belum dijalankan di sini. Pada [isu #1](https://github.com/firesand/Gentoo-EAC-v2-Fortnite/issues/1), seorang pengguna melaporkan pada 10 Desember 2026 bahwa Fortnite berjalan pada Gentoo dengan susunan yang berbeda: OpenRC tanpa elogind (turnstile dan seatd), dengan `libsystemd` dari benzene-overlay; `doas` sebagai pengganti `sudo`; partisi EFI di `/efi`; dan dracut yang diatur untuk membuat *unified kernel image*. Di sana `eac-check` lulus dengan Secure Boot aktif, kecuali pemeriksaan untuk perkakas pembersih kernel. Gim dipasang dengan Epic Games Launcher, lalu juga dijalankan dari Faugus Launcher.

Tiga perubahan pada `install-eac-boot` dibuat berdasarkan laporan itu pada 11 Desember 2026: skrip meminta dracut membuat initramfs biasa, menemukan sendiri partisi EFI di `/efi` atau `/boot`, dan tidak lagi memaksa `eclean-kernel` memakai susunan standar jika partisi EFI berisi *unified kernel image*. Yang diperiksa pada komputer yang diuji: `--dry-run` menampilkan langkah yang sama seperti sebelumnya, kecuali opsi dracut yang baru; dracut, yang dijalankan secara manual dengan `uefi="yes"` pada pengaturannya, menghasilkan *unified kernel image* dengan perintah lama dan initramfs biasa dengan perintah baru; pencarian partisi EFI dicoba dengan pengganti `findmnt`; dan penanganan `eclean-kernel` dicoba dengan `eclean-kernel --pretend` pada folder uji. Pemasangan yang sesungguhnya dengan skrip yang telah diubah belum pernah dijalankan pada komputer mana pun.

### Perubahan Setelah Peninjauan Kode

Pada 12 Desember 2026 skrip-skrip ini diubah setelah kodenya ditinjau. Skrip pengunduh dan skrip pemasang kini bekerja di samping berkas yang sedang dipakai, seperti dijelaskan pada bagian "Menjaga agar Tetap Berfungsi". Kernel yang disimpan untuk kembali ke versi sebelumnya adalah kernel yang terpasang. Entri *firmware* dicocokkan berdasarkan partisinya, tidak hanya berdasarkan nama berkasnya, sehingga berkas bernama sama pada partisi lain tidak dianggap sebagai entri tersebut. `eac-check` kini juga memeriksa initramfs, entri *boot*, dan entri *firmware*, serta menampilkan berkas *boot* di bawah "Installed files". Skrip pengunduh dan skrip pemasang tidak lagi berhenti tanpa pesan pada sistem yang tidak memiliki paket `x11-drivers`. Jendela tidak lagi melaporkan "siap" selama masih ada pemeriksaan yang dilewati. Adaptor mengatur mode pemblokiran soket setiap kali layanan Epic dimulai, opsi `--check` tidak lagi meloloskan berkas unit yang pengaturannya tidak lengkap, dan `uninstall.sh` mempertahankan berkas pengaturan yang telah diubah.

Perubahan itu dicoba dengan tiga uji mandiri, yang menjalankan skrip terhadap pengganti perkakas sistem di dalam folder tersendiri: `eac-boot/tests/selftest.py` (58 pemeriksaan saat itu, kini 74), `eac-openrc/tests/selftest.py` (61 pemeriksaan), dan `gui/tests/selftest.py` (36 pemeriksaan saat itu, kini 37, masing-masing dengan PyQt6 dan PySide6). Jika dijalankan terhadap skrip, jendela, dan adaptor sebelum perubahan, uji yang sama gagal pada kesalahan-kesalahan yang disebutkan dalam peninjauan. Pada komputer yang diuji, bagian yang tidak mengubah apa pun dijalankan secara nyata: `fetch-cachyos-eac --list`, `install-eac-boot --dry-run`, `eac-entry show`, serta `eac-check` dengan dan tanpa hak *root*. Pemeriksaan lengkap melaporkan semua pemeriksaan lulus pada *boot* Fortnite, termasuk pemeriksaan baru pada partisi EFI. Skrip pemasang yang telah diubah kemudian dijalankan secara nyata satu kali, dari jendela, sebagai perbaikan untuk kernel terpasang 7.3.7-3: skrip menulis berkas *boot* yang baru di samping berkas lama, memeriksanya, lalu mengganti namanya, dan komputer menjalankan *boot* Fortnite dari berkas tersebut, tempat pemeriksaan lengkap kembali melaporkan semua pemeriksaan lulus. Adaptor yang telah diubah dipasang dan layanannya dimulai ulang pada hari yang sama, lalu Fortnite berjalan pada *boot* tersebut. Pengunduhan yang sesungguhnya dan pembaruan ke kernel yang berbeda menyusul pada 17 Desember 2026, seperti dijelaskan pada bagian berikutnya. Kembali ke kernel yang disimpan belum pernah dijalankan secara nyata.

### Repositori Kedua untuk Pengunduhan

Pada 17 Desember 2026 repositori generik CachyOS masih mencantumkan kernel EAC 7.3.7-3, dan tidak ada kernel yang tercantum di sana yang dibangun sejak 4 Desember 2026, padahal indeksnya masih berubah pada hari itu juga. Repositori untuk x86-64-v3 dan x86-64-v4 mencantumkan 7.3.9-1, yaitu berkas x86_64 biasa yang sama pada keduanya, yang dibangun untuk pengandar NVIDIA yang sama. `fetch-cachyos-eac` hanya membaca repositori generik sehingga melaporkan bahwa tidak ada yang perlu diperbarui. Kini skrip itu juga membaca repositori x86-64-v3, seperti dijelaskan pada langkah 3. Penyebab tertinggalnya repositori generik tidak diketahui.

Pengelola *boot* dan kunci penanda tangan hanya tercantum di repositori generik, sehingga keduanya dibaca. Perubahan ini dicoba dengan enam belas pemeriksaan tambahan dalam `eac-boot/tests/selftest.py`, dan `fetch-cachyos-eac --list` dijalankan secara nyata pada komputer yang diuji, yang kemudian menawarkan 7.3.9-1. Pada hari yang sama pembaruan itu dilakukan pada komputer yang diuji, melalui jendela: 7.3.9-1 beserta modul NVIDIA-nya diunduh dari repositori x86-64-v3, sidik jari sertifikat dan tanda tangannya terbukti cocok, dan berkas 7.3.7-3 disimpan untuk kembali ke versi sebelumnya. Skrip pemasang menulis berkas *boot* yang baru di samping berkas lama, memeriksanya, lalu mengganti namanya. Komputer dimulai ulang ke 7.3.9-1 dengan tombol mulai ulang pada jendela, pemeriksaan yang tidak memerlukan hak *root* lulus di sana, dan Fortnite berjalan. Pemeriksaan lengkap belum dijalankan dari jendela sejak pembaruan itu.

## Penghargaan dan Sumber

- Tim CachyOS, atas kernel EAC, systemd-boot bertanda tangan, sertifikat, dan [panduan mereka](https://wiki.cachyos.org/configuration/easy_anti_cheat/). Panduan ini hanya membawa hasil kerja mereka ke Gentoo.
- [Panduan penyiapan EAC Linux v2 dari Epic](https://www.easy.ac/support/articles#linux-setup) dan [sumber eBPF milik Epic](https://github.com/EpicGames/eac-ebpf).
- [EACv2-Void-Linux](https://github.com/kawaiiepic/EACv2-Void-Linux), atas gagasan menyediakan aktivasi soket bagi layanan Epic pada sistem init selain systemd. Tidak ada kode yang diambil dari proyek tersebut.
- [cachy-arch](https://github.com/vylness/cachy-arch), pendekatan yang sama pada Arch Linux, dan pekerjaan untuk NixOS pada [chaotic-cx/nyx](https://github.com/chaotic-cx/nyx/pull/4034).
- Pengguna r/Gentoo yang pertama kali melaporkan Fortnite berjalan pada Gentoo dengan OpenRC.

## Lisensi

Skrip dan panduan ini dirilis dengan Lisensi MIT; lihat `LICENSE`. Berkas yang diunduh skrip dari Epic dan CachyOS bukan bagian dari proyek ini dan tetap tunduk pada ketentuannya masing-masing.

Proyek ini tidak resmi dan tidak berafiliasi dengan Gentoo, CachyOS, ataupun Epic Games.
