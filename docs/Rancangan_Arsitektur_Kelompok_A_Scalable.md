Rancangan Arsitektur Puisi Scalable
Grup A
PACS262521 - Pengembangan Perangkat Lunak Scalable
Tim A
Kenji Ratanaputra 24/534421/PA/22664
Hammam Muhammad Yazid 24/534894/PA/22687
Rafael Mahardika Arya D 24/536279/PA/22755
Diayu Nur Aini 24/537751/PA/22792
DEPARTEMEN ILMU KOMPUTER DAN ELEKTRONIKA
FAKULTAS MATEMATIKA DAN ILMU PENGETAHUAN ALAM
UNIVERSITAS GADJAH MADA
2026

1. Pendahuluan
1.1 Latar Belakang
Pada Tugas sebelumnya, aplikasi publikasi puisi berfungsi sebagai tempat pengguna
melakukan registrasi, login, mengunggah puisi, dan melihat daftar karya. Ketika platform
berkembang menjadi layanan publik, kebutuhan pengguna bertambah. Pembaca perlu
melihat karya dari banyak akun, menjelajahi profil penulis, mencari puisi berdasarkan judul
atau keyword, serta memberi apresiasi terhadap karya.
Perubahan kebutuhan tersebut membuat pola monolitik kurang ideal untuk
dikembangkan lebih jauh. Global Feed, Search, Like, profil, dan pemrosesan teks memiliki
karakteristik beban yang berbeda. Feed dan Search cenderung read-heavy, Like memiliki
write traffic yang tinggi pada karya populer, sedangkan Auto-tagging membutuhkan
komputasi latar belakang. Jika seluruh fungsi tetap berada dalam satu backend, scaling satu
fitur dapat memaksa seluruh aplikasi ikut direplikasi.
Oleh karena itu, aplikasi dirancang ulang menjadi Social Poetry Platform dengan
atomic microservices dan Event-Driven Architecture. Tujuannya bukan sekadar
memperbanyak service, melainkan memisahkan kapabilitas bisnis agar beban, deployment,
data, dan kegagalan dapat dikelola secara lebih terarah.
1.2 Permasalahan Arsitektur Sebelumnya
Permasalahan Dampak pada platform puisi
Request pengguna harus kembali ke instance tertentu atau
Session tersimpan
memakai Sticky Session; perpindahan server dapat membuat
pada RAM lokal
session tidak ditemukan.
Ketika feed atau analisis puisi sibuk, seluruh backend monolitik
Scale all-or-nothing
cenderung ikut direplikasi.
Database tunggal Pembacaan feed, pencarian, autentikasi, dan penulisan berebut
menjadi bottleneck resource pada satu database.
Pemrosesan sinkron
Pengguna harus menunggu analisis keyword selesai sebelum
memperlambat
memperoleh response jika NLP dijalankan dalam request utama.
publikasi
Gangguan pada satu bagian backend dapat memengaruhi fungsi
Coupling antarfungsi
lain yang berjalan dalam proses aplikasi yang sama.
Keterbatasan Sulit menelusuri transaksi yang berpindah antarkomponen ketika
observability aplikasi berkembang.
1.3 Tujuan Pengembangan
● Mengembangkan aplikasi menjadi platform publik untuk penulis dan pembaca puisi.
● Memecah backend menjadi service kecil berdasarkan kapabilitas bisnis yang dapat
di-deploy dan di-scale secara independen.
● Menghilangkan ketergantungan request terhadap session di RAM lokal dengan
pendekatan stateless.
● Memproses auto-tagging dan propagasi feed/search melalui RabbitMQ secara
asynchronous.
● Menerapkan Redis dan caching bertingkat untuk read-heavy workload.
● Menerapkan database-per-service tanpa cross-database query langsung.

● Menyediakan Nginx sebagai reverse proxy dan gerbang akses.
● Menyediakan observability, SLI, SLO, serta mekanisme reliability untuk mengukur
kualitas layanan.
2. Pengembangan Fitur Aplikasi
2.1 Gambaran Fitur Aplikasi Sebelumnya
Fitur pada implementasi sebelumnya berpusat pada pengelolaan karya milik
pengguna yang sedang login. Pengguna dapat membuat akun, melakukan autentikasi,
mengisi judul dan isi puisi, memilih template gambar, meminta preview, lalu menyimpan
puisi. Daftar puisi diambil berdasarkan user_id yang diperoleh dari PHP Session. Gambar
hasil pemrosesan disimpan pada S3, sedangkan database menyimpan metadata dan key
object gambar.
2.2 Penambahan Fitur Aplikasi
Fitur Tujuan Jenis Proses
Auto-tagging Menghasilkan kata kunci dari isi Asynchronous NLP
puisi secara otomatis.
Ekstraksi tema Mengklasifikasikan satu atau dua Asynchronous NLP
tema dari daftar tema tetap.
Public poetry feed Menampilkan puisi publik dari Synchronous read + cache
berbagai pengguna.
Search by keyword Mencari puisi berdasarkan judul, Synchronous query, indeks
isi, tag, dan tema. dapat diperbarui async
Profil dan histori Menampilkan informasi publik Synchronous read + cache
pengguna dan daftar puisi
publiknya.
Like dan engagement Menyimpan like unik dan Synchronous write +
menampilkan jumlah like. asynchronous aggregation
2.3 Cara Kerja Fitur Aplikasi
a. Auto-tagging dan Ekstraksi Tema.
Begitu penyair menekan Submit, sistem membaca isi puisi dan secara
otomatis memberi label: beberapa kata kunci (misalnya "hujan", "senja", "ibu") dan
satu atau dua tema dari daftar tema tetap (misalnya kerinduan, alam, perjuangan,
religi, kehilangan, sosial). Penyair tidak perlu mengetik tag sendiri, dan pembaca bisa
mencari puisi berdasarkan tag tersebut.
Proses ini berjalan di belakang layar. Penyair langsung mendapat konfirmasi
"puisi tersimpan", dan beberapa detik kemudian tag muncul di kartu puisinya.
Mengapa asinkron? Karena analisis teks adalah pekerjaan yang butuh banyak CPU
dan memori (memuat model bahasa), dan tidak boleh membuat tombol Submit
terasa lambat.
b. Explore (FYP)

Explore merupakan halaman publik yang membantu pembaca menemukan
puisi yang diterbitkan oleh pengguna lain. Halaman ini berbeda dari daftar puisi
pribadi karena kontennya berasal dari kumpulan puisi yang berstatus publik dan
telah memenuhi aturan visibilitas. Kartu puisi menampilkan username, foto atau logo
profil, judul, cuplikan isi puisi, tag, tema, serta jumlah like apabila fitur interaksi
diaktifkan. Pengguna dapat membuka detail puisi atau profil penyair untuk melihat
karya publik lainnya.
1) Public Poetry Feed
Public Poetry Feed menyediakan daftar puisi publik berdasarkan waktu
publikasi (newest first). Explore Service membaca data dari read model yang
telah disiapkan untuk kebutuhan feed, bukan melakukan join lintas database
service pada setiap request. Hasil halaman pertama dan halaman berikutnya
menggunakan cursor pagination agar lebih stabil ketika konten baru terus
masuk.
2) Search by Keyword
Fitur pencarian menerima kata atau frasa dari pengguna dan
mencocokkannya dengan judul, isi puisi, keyword hasil auto-tagging, serta
tema. Query perlu dinormalisasi, dibatasi panjangnya, dan divalidasi agar
pencarian tidak menjadi beban yang tidak terkendali. Pada implementasi
awal, pencarian dapat menggunakan full-text index pada database milik
Explore Service atau search read model. Jika volume data dan kebutuhan
relevansi meningkat, indeks dapat dipindahkan ke mesin pencarian khusus
seperti OpenSearch tanpa mengubah kontrak API yang digunakan frontend.
Search Service dapat diimplementasikan sebagai modul di dalam
Explore Service pada tahap awal, bukan microservice terpisah. Pilihan ini
mengurangi jumlah container, endpoint, dan mekanisme komunikasi yang
harus dikelola kelompok. Apabila beban pencarian kelak berbeda jauh dari
feed, modul pencarian dapat diekstrak menjadi layanan tersendiri. Hasil
pencarian juga dapat di-cache berdasarkan query yang telah dinormalisasi,
filter, dan cursor.
3) Profil dan histori
Ketika pembaca memilih username atau foto profil pada kartu puisi,
frontend membuka halaman profil publik penyair. Informasi yang ditampilkan
dapat mencakup username, foto profil, bio singkat, jumlah puisi publik, dan
daftar karya yang telah diterbitkan. Histori puisi harus menggunakan filter
visibility=PUBLIC sehingga draft atau puisi privat tidak ikut terbaca. User
Service menjadi sumber data identitas publik, sedangkan Explore Service
menyediakan daftar publikasi melalui read model.
4) Like dan engagement
Fitur like memungkinkan pengguna memberikan apresiasi pada puisi
yang dibaca. Like Service memvalidasi identitas pengguna, memastikan
pengguna belum menyukai puisi yang sama, kemudian menyimpan relasi
user_id dan poem_id dengan batasan unik. Operasi like dan unlike harus
idempotent sehingga pengiriman request berulang tidak membuat jumlah like
bertambah secara keliru. Setelah perubahan tersimpan, Like Service
menerbitkan event like.created atau like.removed untuk memperbarui
agregasi jumlah like dan menginvalidasi cache terkait.
2.4 Alasan Pemilihan Fitur

Auto-tagging dan ekstraksi tema dipilih karena dapat memberikan nilai tambah
langsung pada proses publikasi dengan mengurangi input manual dari penyair. Metadata
yang dihasilkan juga dapat digunakan sebagai dasar pencarian dan penemuan karya.
Explore dipilih untuk mengubah aplikasi dari tempat penyimpanan karya pribadi menjadi
platform publikasi yang memungkinkan karya ditemukan oleh pembaca lain.
3. Rancangan Arsitektur Aplikasi
3.1 Gambaran Umum Arsitektur Microservices
Arsitektur target menggunakan pendekatan hybrid Microservices dan Event-Driven
Architecture. Setiap layanan aplikasi memiliki tanggung jawab bisnis yang spesifik, dapat
dijalankan dalam container terpisah, dan dapat direplikasi sesuai kebutuhan kapasitas.
Nginx bertindak sebagai gerbang akses tunggal yang menerima request dari frontend dan
meneruskannya ke service tujuan. Komunikasi sinkron digunakan untuk kebutuhan yang
memerlukan respons langsung, sedangkan RabbitMQ digunakan untuk pekerjaan latar
belakang dan penyebaran event antarservice.
Arsitektur ini tidak mengharuskan seluruh komponen lama diganti. Frontend tetap dapat
didistribusikan melalui S3 dan CloudFront, sedangkan proses pembuatan gambar tetap
menggunakan AWS Lambda dan Jimp. Perubahan utama dilakukan pada aplikasi inti yang
sebelumnya terpusat pada PHP dan MySQL, yaitu memisahkan layanan autentikasi, puisi,
Explore, like, dan analisis. Dengan demikian, migrasi dapat dilakukan bertahap tanpa
menghilangkan fungsi image generation yang sudah tersedia.
3.2 Pembagian Service dan Tanggung Jawab
Service Kapabilitas yang dimiliki Database / data Skala utama
store
Identity Service Register, login, validasi identity_db Jumlah request
access token, role, autentikasi, latency login,
refresh-token lifecycle. CPU.
Profile Service Profil publik, bio, avatar profile_db Read RPS profil, latency,
URL, perubahan profil cache hit.
sendiri.
Poetry Command Create, update, delete, My poetry_db + outbox Write RPS, DB connection,
Service Poems, aturan ownership, write latency.
status publikasi.
Feed Query Global Feed, feed_db (read Feed RPS, p95 latency,
Service Latest/Popular, riwayat puisi projection) cache hit.
publik penulis.
Search Service Query judul, isi, dan tag; search_db / search Query RPS, latency
mengelola search index pencarian, index lag.
projection/index.
Like Service Like, unlike, cek status like, like_db + outbox Interaction RPS, write
unique like relation. latency.
Auto-tagging Konsumsi event puisi, analysis_db Queue depth, job age,
Service ekstraksi keyword, simpan CPU, processing time.
hasil, terbitkan hasil
analisis.

Notification Mengirim notifikasi ketika notif_db bila
Service (opsional) analisis selesai atau terjadi diperlukan
aktivitas tertentu.
Notification Service bersifat opsional dan tidak wajib dibangun pada tahap pertama.
Status analisis dapat terlebih dahulu ditampilkan melalui polling endpoint status puisi,
sehingga kelompok tidak perlu menambah infrastruktur notifikasi real-time sejak awal.
Demikian pula, Search tidak harus menjadi service tersendiri karena dapat dimulai sebagai
modul di Explore Service. Batas layanan dibuat berdasarkan kebutuhan domain dan pola
beban, bukan berdasarkan jumlah fitur antarmuka.
3.3 Penerapan Stateless Architecture
Pada arsitektur baru, layanan API tidak menyimpan session pengguna pada memori
lokal instance. Setelah login, Auth Service menerbitkan access token berbasis JWT dengan
masa berlaku terbatas dan refresh token yang dikelola secara aman. Frontend mengirim
access token pada header Authorization untuk request yang membutuhkan autentikasi.
Setiap instance service memverifikasi token dan mengambil klaim identitas yang diperlukan
tanpa bergantung pada instance yang sebelumnya melayani pengguna.
JWT perlu ditandatangani dengan kunci yang dikelola secara aman, memiliki masa
berlaku, issuer, audience, dan identitas pengguna yang tervalidasi. Refresh token sebaiknya
dapat dicabut atau dirotasi, dan tidak disimpan dalam local storage apabila pendekatan
cookie HttpOnly Secure yang sesuai dapat digunakan. Stateless bukan berarti semua data
tidak disimpan; data bisnis tetap berada di database, sedangkan yang dihilangkan adalah
ketergantungan pada state session lokal server. Jika diperlukan, state pencabutan token
atau refresh token disimpan pada penyimpanan bersama yang dikelola Auth Service.
3.4 Penerapan Event-Driven Architecture dengan RabbitMQ
RabbitMQ berfungsi sebagai message broker yang memisahkan penerbit event dari
consumer yang memprosesnya. Poem Service menerbitkan poem.created setelah data puisi
berhasil disimpan, lalu Analysis Worker mengambil event tersebut untuk menjalankan NLP.
Setelah analisis selesai, worker dapat menerbitkan poem.analyzed agar Explore Service
memperbarui read model dan cache. Like Service juga dapat menerbitkan like.created dan
like.removed untuk memperbarui agregasi engagement.
Event Publisher Consumer Dampak
Memulai ekstraksi
poem.created Poem Service Analysis Worker
keyword dan tema.
Memperbarui
poem.analyzed Analysis Worker Explore Service metadata pencarian
dan feed.
Menambah agregat
Engagement/Aggregatio like dan
like.created Like Service
n Worker menginvalidasi
cache.
Mengurangi agregat
Engagement/Aggregatio like dan
like.removed Like Service
n Worker menginvalidasi
cache.
Memperbarui
poem.visibility_changed Poem Service Explore Service keterlihatan puisi
pada read model.

Untuk mencegah kehilangan event ketika service gagal setelah menyimpan data,
rancangan merekomendasikan transactional outbox. Dalam satu transaksi database, Poem
Service menyimpan record puisi dan record outbox; proses publisher terpisah kemudian
mengirim event dari outbox ke RabbitMQ dan menandainya sebagai terkirim. Consumer
harus idempotent dengan menyimpan event_id yang telah diproses atau menerapkan
operasi upsert yang aman. Pesan yang gagal diproses dapat dicoba ulang dengan backoff
dan dipindahkan ke dead-letter queue setelah melewati batas percobaan.
RabbitMQ dipilih karena kebutuhan sistem berupa antrean pekerjaan dan distribusi event
antarservice dengan pola routing yang jelas. Untuk rancangan awal, durable queue,
persistent message, manual acknowledgement, prefetch limit, retry, dan dead-letter queue
perlu dipertimbangkan. Kafka dapat menjadi alternatif jika kebutuhan berkembang ke event
streaming ber-volume sangat besar, replay event jangka panjang, atau analitik streaming.
Untuk ruang lingkup tugas ini, RabbitMQ lebih sederhana untuk menjelaskan pola
asynchronous task processing.
3.5 Penerapan Redis untuk Caching
Redis digunakan sebagai lapisan cache untuk mengurangi pembacaan berulang ke
database dan mempercepat respons pada fitur yang read-heavy. Data yang sesuai untuk
di-cache antara lain halaman pertama Explore, metadata kartu puisi, profil publik, hasil
pencarian populer, serta agregat jumlah like. Cache menggunakan TTL agar data yang tidak
berubah dapat tetap tersedia sementara waktu, sedangkan event perubahan data digunakan
untuk menginvalidasi atau memperbarui key terkait. Cache tidak dijadikan sumber data
utama karena database service tetap menjadi sumber kebenaran.
Data cache Contoh key Strategi
TTL pendek; invalidasi saat
Feed Explore explore:feed:latest:{cursor}
publikasi baru masuk.
TTL menengah; invalidasi
Profil publik profile:{user_id}
saat profil diperbarui.
TTL; invalidasi saat puisi
Detail puisi publik poem:public:{poem_id}
diedit atau visibilitas berubah.
search:{query_hash}:{filter}:{cur TTL pendek; normalisasi
Hasil pencarian
sor} query dan invalidasi selektif.
Diperbarui dari event; fallback
Jumlah like poem:likes:{poem_id}
ke agregasi database.
Penerapan cache dapat menggunakan pola cache-aside, yaitu service memeriksa Redis
terlebih dahulu dan membaca database apabila cache miss. Setelah data diperoleh, service
menyimpan hasil ke Redis dengan TTL yang sesuai. Cache invalidation perlu
memperhatikan kemungkinan data lama masih terbaca selama beberapa saat, terutama
setelah puisi diubah menjadi privat atau dihapus. Untuk data visibilitas dan otorisasi, sistem
harus mengutamakan pemeriksaan aturan akses dan tidak hanya mengandalkan cache.
3.6 Database-per-Service

Setiap service memiliki database atau schema yang menjadi tanggung jawabnya sendiri.
Auth Service mengelola akun dan profil, Poem Service mengelola konten puisi, Like Service
mengelola relasi interaksi, dan Analysis Worker menyimpan hasil analisis. Explore Service
memiliki read model yang diisi melalui event agar kebutuhan feed dan pencarian tidak perlu
melakukan query lintas database service secara langsung. Database-per-Service
mengurangi coupling skema dan memungkinkan tiap layanan memilih strategi indeks serta
scaling yang sesuai.
Database-per-Service tidak berarti semua service wajib memakai produk database yang
berbeda. Untuk menyederhanakan deployment, beberapa database dapat menggunakan
satu cluster database terkelola pada tahap awal, tetapi tetap dipisahkan secara logis melalui
database/schema, kredensial, dan kepemilikan yang berbeda. Service tidak boleh membaca
atau menulis tabel milik service lain secara langsung. Pertukaran data dilakukan melalui API
atau event yang kontraknya terdokumentasi.
3.7 Penggunaan Nginx sebagai API Gateway
Nginx menjadi reverse proxy dan gerbang akses tunggal dari frontend menuju layanan
backend. Nginx menerima request HTTPS dari CloudFront, menerapkan routing
berdasarkan path, dan meneruskan request ke service yang sesuai. Contoh rute yang dapat
digunakan adalah /api/auth/* menuju Auth Service, /api/poems/* menuju Poem Service,
/api/explore/* menuju Explore Service, dan /api/likes/* menuju Like Service. Nginx juga
dapat menerapkan rate limiting, batas ukuran request, timeout, dan access logging.
Path API Service tujuan Contoh operasi
/api/auth/* Auth Service register, login, refresh, profile
/api/poems/* Poem Service create, edit, detail, publish, status
/api/explore/* Explore Service feed, search, public profile, history
/api/likes/* Like Service like, unlike, like status
/api/media/* Media Service / Lambda preview dan generate image
3.8 Penerapan Containerization
Layanan backend dikemas sebagai container Docker agar dependency, konfigurasi
runtime, dan proses deployment lebih konsisten. Setiap service memiliki Dockerfile dan
konfigurasi environment sendiri, sedangkan komunikasi antarkontainer dilakukan melalui
jaringan internal. Pada tahap pengembangan dan demonstrasi tugas, Docker Compose
dapat digunakan untuk menjalankan Nginx, service aplikasi, RabbitMQ, Redis, dan database
lokal. Untuk deployment produksi, container dapat dijalankan pada orkestrator seperti
Amazon ECS atau Kubernetes dengan health check, autoscaling, rolling deployment, dan
pengelolaan secret.
Lambda tetap menjadi layanan serverless terpisah untuk image processing sehingga
tidak perlu dipaksakan masuk ke container backend. S3 tetap menjadi object storage,
sedangkan CloudFront mendistribusikan frontend dan asset gambar. Pemisahan ini
mempertahankan investasi implementasi sebelumnya sekaligus memperluas arsitektur
backend menjadi beberapa service. Konfigurasi dan secret tidak ditulis langsung di source
code atau image container
4. Alur Kerja dan Infrastruktur Sistem

4.1 Diagram Arsitektur
Gambar X. Diagram Arsitektur Aplikasi
Pada Gambar X, menunjukkan browser atau aplikasi mobile mengakses sistem
melalui CloudFront dan Nginx. Nginx meneruskan request ke layanan sesuai domain,
sementara Redis mempercepat pembacaan data yang sering diminta. RabbitMQ menjadi
jalur komunikasi asinkron antara publisher dan worker, terutama untuk analisis puisi dan
pembaruan agregasi interaksi. Setiap service menyimpan data pada database yang
dikelolanya sendiri, sedangkan Media Service menggunakan Lambda dan S3 untuk
menghasilkan serta menyimpan gambar.
4.2 Alur Komunikasi Synchronous dan Asynchronous
a. Komunikasi Synchronous
Komunikasi synchronous digunakan ketika pengguna membutuhkan hasil
langsung dari operasi yang dilakukan. Contohnya adalah login, mengambil feed
Explore, mencari puisi, membuka profil, meminta detail puisi, dan menyimpan
perubahan like. Request dikirim melalui Nginx ke service tujuan dan service
mengembalikan response HTTP setelah operasi utama selesai. Timeout dan batas
retry harus diatur agar kegagalan satu service tidak membuat request menggantung
terlalu lama.
b. Komunikasi asynchronous
Komunikasi asynchronous digunakan untuk pekerjaan yang tidak perlu
diselesaikan sebelum respons awal diberikan. Setelah puisi tersimpan, Poem
Service menerbitkan event poem.created dan mengembalikan respons sukses
penyimpanan kepada pengguna. Analysis Worker memproses event di belakang
layar dan memperbarui status serta metadata ketika selesai. Mekanisme serupa
digunakan untuk memperbarui jumlah like dan read model Explore setelah event
perubahan diterima.

4.3 Alur Pemrosesan Fitur Baru
4.4 Scalability, Availability, dan Reliability
Scalability dirancang dengan memungkinkan setiap service ditambah instancenya
secara mandiri. Poetry Service dapat ditingkatkan ketika akses dashboard meningkat,
sedangkan jumlah worker dapat ditambah ketika antrean Auto-Tagging bertambah.
Availability dan reliability didukung oleh pemisahan service, retry, DLQ, acknowledgement,
dan fallback ke database ketika Redis tidak tersedia.
Jika worker berhenti, puisi tetap tersimpan dan dapat ditampilkan; pekerjaan tag
menunggu hingga worker tersedia kembali. Puisi privat tetap dibatasi dari dashboard publik.
Endpoint perubahan data memerlukan autentikasi dan pemeriksaan kepemilikan, sedangkan
credential disimpan di luar source code.
5. Kesimpulan
5.1 Kesimpulan Rancangan Arsitektur
Rancangan pengembangan aplikasi Publikasi Karya Sastra Puisi mengusulkan
peralihan dari aplikasi utama yang masih terpusat dan stateful menuju arsitektur hybrid
Microservices dan Event-Driven Architecture. Fitur auto-tagging dan ekstraksi tema diproses
secara asinkron melalui RabbitMQ sehingga pengguna tidak perlu menunggu komputasi
NLP ketika melakukan submit. Explore dibagi menjadi public feed, pencarian, profil dan
histori puisi, serta like agar kebutuhan baca dan interaksi dapat ditangani sesuai
karakteristik masing-masing. Redis, database-per-service, Nginx, Docker, dan observability
melengkapi rancangan untuk mendukung scaling, availability, serta reliability.
Implementasi image generation sebelumnya tetap dipertahankan melalui AWS
Lambda dan Jimp, dengan S3 sebagai object storage dan CloudFront sebagai distribusi
konten. Pendekatan ini mengurangi perubahan yang tidak diperlukan dan menjaga
kesinambungan antara proyek sebelumnya dengan pengembangan arsitektur baru.
Rancangan juga menempatkan Explore Service sebagai read-oriented service yang dapat
menggunakan read model dan cache untuk melayani permintaan pembaca. Dengan
demikian, sistem memiliki pemisahan yang lebih jelas antara jalur transaksi penulisan,
pemrosesan latar belakang, dan jalur pembacaan publik.

Manfaat utama rancangan adalah peningkatan kemampuan sistem untuk menangani
jenis beban yang berbeda tanpa harus menskalakan seluruh aplikasi secara bersamaan.
Proses analisis teks dapat ditingkatkan kapasitasnya dengan menambah worker, sementara
feed dan pencarian dapat dioptimalkan melalui Redis dan read model. Pemisahan database
mengurangi ketergantungan skema antarlayanan dan membuat kepemilikan data lebih jelas.
Selain itu, fitur Explore membuka peluang interaksi antara penyair dan pembaca melalui
pencarian, profil publik, dan apresiasi terhadap karya.

5.2 Perbandingan Arsitektur Sebelumnya dan Arsitektur Baru
| Aspek                               | Arsitektur sebelumnya  | Rancangan arsitektur baru  |
| ----------------------------------- | ---------------------- | -------------------------- |
| Aplikasi utama PHP terpusat; image  |                        | Layanan domain independen  |
Struktur aplikasi
| service terpisah.  |     | dan image service Lambda.  |
| ------------------ | --- | -------------------------- |
JWT/refresh token; API
| State autentikasi  PHP Session pada aplikasi EC2.  |     |     |
| -------------------------------------------------- | --- | --- |
stateless.
Analysis Worker melalui
| Pemrosesan teks  Belum tersedia sebagai worker asinkron.  |     |     |
| --------------------------------------------------------- | --- | --- |
RabbitMQ.
| Daftar puisi terutama berdasarkan user  |     | Public feed, search,  |
| --------------------------------------- | --- | --------------------- |
Explore
| aktif.                         |     | profil/histori, dan like.  |
| ------------------------------ | --- | -------------------------- |
| MySQL terpusat untuk akun dan  |     | Database-per-Service dan   |
Database
| metadata puisi.                            |     | read model Explore.        |
| ------------------------------------------ | --- | -------------------------- |
| CloudFront untuk distribusi konten sesuai  |     | CloudFront ditambah Redis  |
Caching
| konfigurasi.  |     | untuk data dinamis.  |
| ------------- | --- | -------------------- |
Pemisahan static content dan image  Scaling per service dan worker
Scaling
| processing; backend masih terpusat.  |     | berdasarkan beban.  |
| ------------------------------------ | --- | ------------------- |
Metrics, centralized logging,
| Observability  Verifikasi komponen dan integrasi dasar.  |     |     |
| -------------------------------------------------------- | --- | --- |
tracing, dan alert.