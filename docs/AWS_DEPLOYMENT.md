# Opsi Deployment AWS

## 1. Apakah AWS diperlukan untuk menjalankan MVP?

Tidak. Seluruh MVP dapat dijalankan lokal menggunakan Docker Compose. AWS baru diperlukan jika kelompok ingin mempublikasikan aplikasi ke internet, memakai hosting statis/CDN, object storage, atau menguji deployment cloud.

Hands-on AWS sebelumnya menggunakan region `us-east-1` (N. Virginia). Jika kelompok melanjutkan resource dari tugas tersebut, pertahankan region itu agar S3, Lambda, dan CloudFront tetap konsisten dengan konfigurasi sebelumnya.

## 2. Pemetaan komponen lokal ke AWS

| Lokal | Opsi AWS |
|---|---|
| Nginx/API Gateway container | Application Load Balancer + Nginx/ECS service atau API Gateway |
| Docker service containers | Amazon ECS/Fargate atau EKS |
| RabbitMQ | Amazon MQ for RabbitMQ (atau RabbitMQ cluster dikelola sendiri) |
| Redis | Amazon ElastiCache for Redis/Valkey sesuai layanan dan kebijakan AWS saat deployment |
| MySQL service databases | Amazon RDS for MySQL; pisahkan database/cluster per service sesuai kebutuhan HA |
| Frontend Nginx static | S3 static hosting + CloudFront |
| Jaeger | Jaeger/OpenTelemetry Collector pada ECS/EKS atau backend tracing terkelola |
| Prometheus/Grafana | Self-managed pada ECS/EKS/EC2 atau layanan monitoring terkelola |
| Poem image files | S3 Object Storage |
| Legacy image processing | AWS Lambda + Jimp, tetap stateless |

Pilihan final harus disesuaikan biaya lab/akun AWS. Tidak semua komponen perlu dipindahkan sekaligus.

## 3. Topologi cloud yang disarankan

```mermaid
flowchart TB
  User[Pengguna Internet]
  CF[CloudFront]
  S3[S3 Frontend + Media]
  ALB[Application Load Balancer / HTTPS]
  Nginx[Nginx Gateway ECS]
  ECS[ECS/Fargate Services]
  MQ[Amazon MQ RabbitMQ]
  Redis[ElastiCache]
  RDS[Database per service - RDS]
  Obs[Monitoring / Tracing]
  Lambda[Lambda Jimp - optional]
  User --> CF
  CF --> S3
  User --> ALB --> Nginx --> ECS
  ECS <--> MQ
  ECS <--> Redis
  ECS <--> RDS
  ECS --> Obs
  ECS --> Lambda --> S3
```

## 4. High Availability di AWS

Untuk klaim HA, jangan menempatkan semua komponen pada satu EC2:

- Jalankan minimal dua replica untuk API kritis di beberapa Availability Zone.
- Letakkan ALB di depan gateway/service.
- Gunakan ECS service autoscaling berdasarkan CPU/memori/RPS atau metrik antrean yang sesuai.
- Database memerlukan backup, failover, dan opsi Multi-AZ.
- RabbitMQ memerlukan konfigurasi broker yang tahan gangguan; jangan expose port AMQP ke publik.
- Redis memerlukan replication/failover sesuai mode layanan yang dipilih.
- Simpan secret di AWS Secrets Manager/SSM Parameter Store, bukan di image atau GitHub.
- Gunakan private subnet untuk database, Redis, dan broker; hanya gateway/load balancer yang menerima trafik publik.

## 5. Security Group dan port

Jangan membuka port berikut ke `0.0.0.0/0`:
- MySQL 3306
- Redis 6379
- RabbitMQ AMQP 5672
- RabbitMQ Management 15672
- Prometheus 9090
- Jaeger 16686

Akses service internal melalui VPC/network policy. Management UI hanya melalui VPN/bastion/akses terbatas.

## 6. Menyambungkan Lambda dan S3 lama

Resource Lambda/Jimp dan S3 dari Tugas 1 dapat dipertahankan. Untuk menghubungkannya ke aplikasi baru, sediakan Media Service adapter di backend:
1. Browser mengirim permintaan ke endpoint Media Service melalui Nginx.
2. Media Service memvalidasi JWT dan hak akses pemilik puisi.
3. Service memanggil Lambda Function URL atau AWS SDK dengan IAM role.
4. Lambda memproses gambar secara stateless.
5. Media Service menyimpan `image_key` pada Poetry DB dan URL/metadata yang aman dikirim ke Feed projection.

Jangan pernah memasukkan AWS access key ke JavaScript frontend. Gunakan IAM Role/task role.

## 7. Rekomendasi tahapan cloud

1. Jalankan dan uji seluruh Docker Compose lokal.
2. Push source ke GitHub dan siapkan branch deployment.
3. Deploy satu environment staging di AWS dengan VPC/private subnet.
4. Konfigurasikan secrets dan IAM.
5. Deploy gateway, service, RabbitMQ, Redis, dan database.
6. Jalankan smoke test API dan event.
7. Uji worker restart, retry/DLQ, cache fallback, dan autoscaling.
8. Baru siapkan CloudFront/S3 frontend dan domain HTTPS.

AWS tidak wajib untuk menyelesaikan pengembangan lokal; gunakan hanya jika diperlukan untuk demo cloud atau target deployment dosen.
