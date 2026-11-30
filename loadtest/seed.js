// Bulk data generator untuk load test, bukan data demo.
// Jangan dijalankan sebelum demo: skrip ini menambah 60 puisi publik dan
// mengubah peringkat tab Populer. Untuk data demo gunakan seed/seed.py.
import http from 'k6/http';
import { check } from 'k6';

const BASE_URL = __ENV.BASE_URL || 'http://54.159.29.182';
const TOTAL_POEMS = Number(__ENV.TOTAL_POEMS || 60);

export const options = {
  vus: 1,
  iterations: 1,
};

const TOPICS = [
  { title: 'Senja di Dermaga Timur', body: 'Langit jingga perlahan tenggelam di balik ombak tenang, meninggalkan jejak rindu pada layar perahu yang pulang.' },
  { title: 'Hujan Bulan November', body: 'Rintik hujan jatuh membasahi jalanan kota yang sunyi, membawa kenangan lama dan harapan baru di penghujung malam.' },
  { title: 'Pagi di Lereng Merapi', body: 'Kabut tipis menyelimuti pepohonan pinus saat matahari terbit menyapa bumi dengan cahaya hangat dan doa pagi.' },
  { title: 'Catatan Pelaut Tua', body: 'Angin laut berembus kencang menguji keteguhan hati, namun bintang utara selalu menuntun langkah pulang ke rumah.' },
  { title: 'Lampu Kota Tengah Malam', body: 'Di antara gedung tinggi dan langkah tergesa, secangkir kopi menjadi saksi sunyi dari perjuangan dan mimpi sederhana.' },
  { title: 'Nyanyian Pohon Bakau', body: 'Akar-akar kokoh menjaga pantai dari hantaman gelombang, memberi kehidupan bagi burung laut dan nelayan pesisir.' },
];

export default function () {
  const users = [
    { username: 'loadtest_penulis1', password: 'PasswordKuat123!', display_name: 'Penulis Uji Satu' },
    { username: 'loadtest_penulis2', password: 'PasswordKuat123!', display_name: 'Penulis Uji Dua' },
  ];

  const tokens = [];
  for (const u of users) {
    http.post(
      `${BASE_URL}/api/auth/register`,
      JSON.stringify(u),
      { headers: { 'Content-Type': 'application/json' } }
    );

    const loginRes = http.post(
      `${BASE_URL}/api/auth/login`,
      JSON.stringify({ username: u.username, password: u.password }),
      { headers: { 'Content-Type': 'application/json' } }
    );
    check(loginRes, { 'login seed ok': (r) => r.status === 200 });
    if (loginRes.status === 200) {
      tokens.push(loginRes.json('access_token'));
    }
  }

  if (tokens.length === 0) {
    throw new Error('Gagal login akun seed. Pastikan server dan Nginx berjalan normal.');
  }

  let created = 0;
  for (let i = 1; i <= TOTAL_POEMS; i++) {
    const topic = TOPICS[i % TOPICS.length];
    const token = tokens[i % tokens.length];
    const payload = JSON.stringify({
      title: `${topic.title} #${i}`,
      content: `${topic.body} Bait pengiring nomor ${i} tentang alam, waktu, rindu, dan perjalanan hidup manusia.`,
      visibility: 'PUBLIC',
    });

    const res = http.post(`${BASE_URL}/api/poems`, payload, {
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
    });
    if (res.status === 201) {
      created += 1;
    }
  }

  console.log(`Seed selesai: ${created}/${TOTAL_POEMS} puisi publik berhasil dibuat.`);
}
