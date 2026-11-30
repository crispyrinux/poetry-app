const state = {
  token: sessionStorage.getItem('poetry_token') || '',
  user: JSON.parse(sessionStorage.getItem('poetry_user') || 'null'),
  view: 'explore',
  feedCursor: null,
  feedSort: 'latest',
  currentProfileId: null,
  searchQuery: '',
  editingPoem: null,
  likedPoems: new Set(),
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

async function refreshSession() {
  const response = await fetch('/api/auth/refresh', {
    method: 'POST',
    credentials: 'same-origin',
  });
  if (!response.ok) {
    state.token = '';
    state.user = null;
    sessionStorage.removeItem('poetry_token');
    sessionStorage.removeItem('poetry_user');
    updateAccountUI();
    return false;
  }
  const result = await response.json();
  state.token = result.access_token;
  state.user = result.user;
  sessionStorage.setItem('poetry_token', state.token);
  sessionStorage.setItem('poetry_user', JSON.stringify(state.user));
  updateAccountUI();
  return true;
}

async function api(path, options = {}, allowRefresh = true) {
  const headers = new Headers(options.headers || {});
  if (state.token) headers.set('Authorization', `Bearer ${state.token}`);
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json');

  const response = await fetch(path, {
    ...options,
    headers,
    credentials: 'same-origin',
  });

  if (response.status === 401 && allowRefresh && !path.startsWith('/api/auth/')) {
    const refreshed = await refreshSession();
    if (refreshed) return api(path, options, false);
  }

  const raw = await response.text();
  let data = {};
  if (raw) {
    try { data = JSON.parse(raw); } catch { data = { detail: raw }; }
  }

  if (!response.ok) {
    const message = data.detail || data.message || `Request gagal (${response.status})`;
    throw new Error(message);
  }
  return data;
}

async function syncLikeStates(container) {
  if (!state.token || !container) return;
  const ids = [...new Set([...container.querySelectorAll('[data-poem-id]')]
    .map((card) => card.dataset.poemId).filter(Boolean))].slice(0, 50);
  if (!ids.length) return;

  try {
    const params = new URLSearchParams({ poem_ids: ids.join(',') });
    const result = await api(`/api/likes/status?${params.toString()}`);
    for (const [poemId, status] of Object.entries(result.items || {})) {
      if (status.liked) state.likedPoems.add(poemId);
      else state.likedPoems.delete(poemId);
      const card = container.querySelector(`[data-poem-id="${CSS.escape(poemId)}"]`);
      const button = card?.querySelector('[data-action="like"]');
      if (button) {
        button.classList.toggle('liked', status.liked);
        button.innerHTML = `${status.liked ? '♥' : '♡'} <strong>${Number(status.like_count || 0)}</strong> apresiasi`;
      }
    }
  } catch (error) {
    console.warn('Status like belum dapat diperbarui:', error.message);
  }
}


function escapeHtml(value = '') {
  return String(value).replace(/[&<>"']/g, (character) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[character]);
}

function shortDate(value) {
  if (!value) return '';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString('id-ID', { day: 'numeric', month: 'short', year: 'numeric' });
}

function notify(message, isError = false) {
  const box = $('#page-message');
  box.textContent = message;
  box.classList.toggle('error', isError);
  box.classList.remove('hidden');
  window.clearTimeout(notify.timer);
  notify.timer = window.setTimeout(() => box.classList.add('hidden'), 4500);
}

function updateAccountUI() {
  const loggedIn = Boolean(state.token && state.user);
  $('#login-open').classList.toggle('hidden', loggedIn);
  $('#logout-button').classList.toggle('hidden', !loggedIn);
  $('#account-label').textContent = loggedIn ? `@${state.user.username}` : 'Jelajahi karya';
  $$('.auth-required').forEach((button) => button.classList.toggle('hidden', !loggedIn));
}

function setView(view) {
  if (['mine', 'profile-me'].includes(view) && !state.token) {
    openAuth('login');
    return;
  }

  state.view = view;
  $$('.view').forEach((element) => element.classList.remove('active'));
  const id = view === 'profile' || view === 'profile-me' ? 'view-profile' : `view-${view}`;
  $(`#${id}`)?.classList.add('active');
  $$('.nav-item').forEach((button) => button.classList.toggle('active', button.dataset.view === view));

  if (view === 'explore') loadFeed(true);
  if (view === 'mine') loadMine();
  if (view === 'profile-me') openProfile(state.user.user_id);
  if (view === 'search' && state.searchQuery) runSearch(state.searchQuery);
}

function renderTags(tags = [], themes = []) {
  const tagHtml = tags.map((tag) => `<span class="tag">#${escapeHtml(tag.keyword)}</span>`).join('');
  const themeHtml = themes.map((theme) => `<span class="tag theme">${escapeHtml(theme.theme)}</span>`).join('');
  return tagHtml + themeHtml;
}

function renderCard(poem, owner = false) {
  const username = poem.author_username || 'penulis';
  const displayName = poem.author_display_name || username;
  const initial = (displayName.trim()[0] || 'P').toUpperCase();
  const tags = renderTags(poem.tags || [], poem.themes || []);
  const isLiked = state.likedPoems.has(poem.poem_id);
  const avatar = poem.author_avatar_url
    ? `<img src="${escapeHtml(poem.author_avatar_url)}" alt="">`
    : escapeHtml(initial);
  const actions = owner
    ? `<div class="owner-actions"><button class="mini-button" data-action="edit" data-id="${escapeHtml(poem.poem_id)}">Edit</button><button class="mini-button" data-action="delete" data-id="${escapeHtml(poem.poem_id)}">Hapus</button></div>`
    : '';
  const likeControl = owner
    ? `<span class="like-count-static">♥ <strong>${Number(poem.like_count || 0)}</strong> apresiasi</span>`
    : `<button class="like-button ${isLiked ? 'liked' : ''}" data-action="like" data-id="${escapeHtml(poem.poem_id)}">${isLiked ? '♥' : '♡'} <strong>${Number(poem.like_count || 0)}</strong> apresiasi</button>`;

  return `
    <article class="poem-card" data-poem-id="${escapeHtml(poem.poem_id)}">
      <div class="poem-meta">
        <div class="avatar">${avatar}</div>
        <button class="author-link" data-action="profile" data-user-id="${escapeHtml(poem.author_id)}">${escapeHtml(displayName)} <span style="color:#999;font-weight:400">@${escapeHtml(username)}</span></button>
        <span class="date">${shortDate(poem.created_at)}</span>
      </div>
      <h2 class="poem-title"><button class="poem-read-link" data-action="read" data-id="${escapeHtml(poem.poem_id)}">${escapeHtml(poem.title)}</button></h2>
      <p class="poem-excerpt">${escapeHtml(poem.excerpt || poem.content || '')}</p>
      ${tags ? `<div class="tag-row">${tags}</div>` : `<div class="tag-row"><span class="no-tags">${poem.analysis_status === 'COMPLETED' ? 'Belum ada keyword yang sesuai' : 'Keyword dan tema sedang diproses...'}</span></div>`}
      <div class="poem-footer">
        ${likeControl}
        <span class="analysis-status">${poem.analysis_status === 'COMPLETED' ? 'Analisis selesai' : (poem.analysis_status === 'PROCESSING' ? 'Analisis berjalan' : 'Analisis diproses')}</span>
        ${actions}
      </div>
    </article>`;
}

async function loadFeed(reset = false) {
  const list = $('#feed-list');
  if (reset) {
    state.feedCursor = null;
    list.innerHTML = '<div class="empty-state">Memuat puisi...</div>';
  }
  try {
    const params = new URLSearchParams({ limit: '20', sort: state.feedSort });
    if (state.feedCursor && state.feedSort === 'latest') params.set('cursor', state.feedCursor);
    const result = await api(`/api/feed?${params.toString()}`);
    if (reset) list.innerHTML = '';
    if (!result.items.length && reset) {
      list.innerHTML = '<div class="empty-state">Belum ada puisi publik. Jadilah yang pertama membagikan karya.</div>';
    } else {
      list.insertAdjacentHTML('beforeend', result.items.map((poem) => renderCard(poem)).join(''));
    }
    state.feedCursor = result.next_cursor;
    $('#load-more').classList.toggle('hidden', !result.has_more);
    await syncLikeStates(list);
  } catch (error) {
    list.innerHTML = `<div class="empty-state">${escapeHtml(error.message)}<br><br>Pastikan service sudah berjalan.</div>`;
  }
}

async function loadMine() {
  const list = $('#mine-list');
  list.innerHTML = '<div class="empty-state">Memuat arsip puisimu...</div>';
  try {
    const result = await api('/api/poems/mine?limit=100');
    const poems = result.items || [];
    list.innerHTML = poems.length
      ? poems.map((poem) => renderCard({ ...poem, excerpt: poem.content }, true)).join('')
      : '<div class="empty-state">Kamu belum menerbitkan puisi.</div>';
    await syncLikeStates(list);
  } catch (error) {
    list.innerHTML = `<div class="empty-state">${escapeHtml(error.message)}</div>`;
  }
}

async function runSearch(query) {
  const cleanQuery = query.trim();
  state.searchQuery = cleanQuery;
  setViewWithoutReload('search');
  $('#search-summary').textContent = cleanQuery ? `Hasil pencarian untuk “${cleanQuery}”` : 'Masukkan kata atau frasa untuk mencari puisi.';
  const list = $('#search-list');
  if (!cleanQuery) { list.innerHTML = ''; return; }
  list.innerHTML = '<div class="empty-state">Mencari puisi...</div>';
  try {
    const params = new URLSearchParams({ q: cleanQuery, limit: '30' });
    const result = await api(`/api/search?${params.toString()}`);
    list.innerHTML = result.items.length
      ? result.items.map((poem) => renderCard(poem)).join('')
      : '<div class="empty-state">Belum ada puisi yang cocok dengan kata kunci tersebut.</div>';
    $('#search-summary').textContent = `${result.count} hasil untuk “${cleanQuery}”`;
    await syncLikeStates(list);
  } catch (error) {
    list.innerHTML = `<div class="empty-state">${escapeHtml(error.message)}</div>`;
  }
}

function setViewWithoutReload(view) {
  state.view = view;
  $$('.view').forEach((element) => element.classList.remove('active'));
  $('#view-search').classList.add('active');
  $$('.nav-item').forEach((button) => button.classList.toggle('active', button.dataset.view === view));
}

async function openProfile(userId) {
  state.currentProfileId = userId;
  state.view = userId === state.user?.user_id ? 'profile-me' : 'profile';
  $$('.view').forEach((element) => element.classList.remove('active'));
  $('#view-profile').classList.add('active');
  $$('.nav-item').forEach((button) => button.classList.toggle('active', button.dataset.view === 'profile-me' && userId === state.user?.user_id));
  const target = $('#profile-content');
  target.innerHTML = '<div class="empty-state">Memuat profil...</div>';

  try {
    const [profile, history] = await Promise.all([
      api(`/api/profiles/${encodeURIComponent(userId)}`),
      api(`/api/feed/users/${encodeURIComponent(userId)}/poems?limit=30`),
    ]);
    const initial = (profile.display_name || profile.username || 'P').trim()[0].toUpperCase();
    const avatar = profile.avatar_url ? `<img class="avatar profile-large" src="${escapeHtml(profile.avatar_url)}" alt="">` : `<div class="avatar profile-large">${escapeHtml(initial)}</div>`;
    target.innerHTML = `
      <div class="profile-header">
        <div class="profile-top">${avatar}<div><p class="eyebrow">PROFIL PENULIS</p><h1>${escapeHtml(profile.display_name)}</h1><div class="subheading">@${escapeHtml(profile.username)}</div></div></div>
        <p class="profile-bio">${escapeHtml(profile.bio || 'Belum ada bio.')}</p>
        <span class="profile-count">${history.items.length} karya publik pada halaman ini</span>
        ${userId === state.user?.user_id ? '<div class="profile-actions"><button class="button button-outline" id="edit-profile">Edit profil</button></div>' : ''}
      </div>
      <div class="page-heading"><div><p class="eyebrow">ARSIP PUBLIK</p><h1>Karya penulis.</h1></div></div>
      <div class="poem-list">${history.items.length ? history.items.map((poem) => renderCard(poem)).join('') : '<div class="empty-state">Belum ada puisi publik.</div>'}</div>`;
    await syncLikeStates(target);
    $('#edit-profile')?.addEventListener('click', editProfile);
  } catch (error) {
    target.innerHTML = `<div class="empty-state">${escapeHtml(error.message)}</div>`;
  }
}

async function editProfile() {
  try {
    const current = await api('/api/profiles/me');
    const displayName = window.prompt('Nama tampilan', current.display_name);
    if (displayName === null) return;
    const bio = window.prompt('Bio singkat', current.bio || '');
    if (bio === null) return;
    await api('/api/profiles/me', { method: 'PATCH', body: JSON.stringify({ display_name: displayName, bio, avatar_url: current.avatar_url || null }) });
    notify('Profil berhasil diperbarui.');
    await openProfile(state.user.user_id);
  } catch (error) { notify(error.message, true); }
}

function openAuth(mode = 'login') {
  const register = mode === 'register';
  $('#auth-title').textContent = register ? 'Buat akun Ruang Puisi' : 'Masuk ke Ruang Puisi';
  $('#auth-eyebrow').textContent = register ? 'MULAI MENULIS' : 'SELAMAT DATANG';
  $('#register-fields').classList.toggle('hidden', !register);
  $('#auth-password').autocomplete = register ? 'new-password' : 'current-password';
  $('#auth-submit').textContent = register ? 'Daftar' : 'Masuk';
  $('#switch-label').textContent = register ? 'Sudah punya akun?' : 'Belum punya akun?';
  $('#switch-auth').textContent = register ? 'Masuk' : 'Daftar';
  $('#auth-error').textContent = '';
  $('#auth-dialog').dataset.mode = mode;
  $('#auth-dialog').showModal();
}

function openPoemDialog(poem = null) {
  if (!state.token) { openAuth('login'); return; }
  state.editingPoem = poem;
  $('#poem-dialog-title').textContent = poem ? 'Edit puisi' : 'Tulis puisi baru';
  $('#poem-id').value = poem?.id || poem?.poem_id || '';
  $('#poem-title').value = poem?.title || '';
  $('#poem-content').value = poem?.content || '';
  $('#poem-visibility').value = poem?.visibility || 'PUBLIC';
  $('#poem-error').textContent = '';
  $('#poem-submit').textContent = poem ? 'Simpan perubahan' : 'Publikasikan puisi';
  $('#poem-dialog').showModal();
}

async function submitAuth(event) {
  event.preventDefault();
  const mode = $('#auth-dialog').dataset.mode || 'login';
  const username = $('#auth-username').value.trim();
  const password = $('#auth-password').value;
  const button = $('#auth-submit');
  button.disabled = true;
  $('#auth-error').textContent = '';
  try {
    if (mode === 'register') {
      const body = {
        username,
        password,
        display_name: $('#register-display').value.trim(),
        email: $('#register-email').value.trim() || null,
      };
      await api('/api/auth/register', { method: 'POST', body: JSON.stringify(body) });
    }
    const result = await api('/api/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) });
    state.token = result.access_token;
    state.user = result.user;
    sessionStorage.setItem('poetry_token', state.token);
    sessionStorage.setItem('poetry_user', JSON.stringify(state.user));
    $('#auth-dialog').close();
    updateAccountUI();
    notify(mode === 'register' ? 'Akun berhasil dibuat. Selamat datang!' : 'Berhasil masuk.');
    setView('explore');
  } catch (error) {
    $('#auth-error').textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

async function submitPoem(event) {
  event.preventDefault();
  const id = $('#poem-id').value;
  const body = {
    title: $('#poem-title').value.trim(),
    content: $('#poem-content').value.trim(),
    visibility: $('#poem-visibility').value,
  };
  $('#poem-submit').disabled = true;
  $('#poem-error').textContent = '';
  try {
    if (id) {
      await api(`/api/poems/${encodeURIComponent(id)}`, { method: 'PUT', body: JSON.stringify(body) });
      notify('Puisi diperbarui. Analisis sedang dijalankan ulang.');
    } else {
      await api('/api/poems', { method: 'POST', body: JSON.stringify(body) });
      notify('Puisi tersimpan. Keyword dan tema sedang diproses.');
    }
    $('#poem-dialog').close();
    if (state.view === 'mine') await loadMine();
    else setView('explore');
  } catch (error) {
    $('#poem-error').textContent = error.message;
  } finally {
    $('#poem-submit').disabled = false;
  }
}

async function handlePoemAction(event) {
  const button = event.target.closest('[data-action]');
  if (!button) return;
  const action = button.dataset.action;
  const id = button.dataset.id;

  if (action === 'profile') {
    await openProfile(button.dataset.userId);
    return;
  }
  if (action === 'read') {
    try {
      const poem = await api(`/api/feed/poems/${encodeURIComponent(id)}`);
      const dialog = $('#detail-dialog');
      $('#detail-title').textContent = poem.title;
      $('#detail-author').textContent = `@${poem.author_username || 'penulis'} · ${shortDate(poem.created_at)}`;
      $('#detail-content').textContent = poem.content;
      $('#detail-tags').innerHTML = renderTags(poem.tags || [], poem.themes || []);
      dialog.showModal();
    } catch (error) { notify(error.message, true); }
    return;
  }
  if (action === 'edit') {
    try {
      const poem = await api(`/api/poems/${encodeURIComponent(id)}`);
      openPoemDialog(poem);
    } catch (error) { notify(error.message, true); }
    return;
  }
  if (action === 'delete') {
    if (!window.confirm('Hapus puisi ini? Tindakan ini tidak dapat dibatalkan.')) return;
    try {
      await api(`/api/poems/${encodeURIComponent(id)}`, { method: 'DELETE' });
      notify('Puisi berhasil dihapus.');
      await loadMine();
    } catch (error) { notify(error.message, true); }
    return;
  }
  if (action === 'like') {
    if (!state.token) { openAuth('login'); return; }
    const liked = state.likedPoems.has(id);
    try {
      const result = await api(`/api/likes/${encodeURIComponent(id)}`, { method: liked ? 'DELETE' : 'POST' });
      if (result.liked) state.likedPoems.add(id); else state.likedPoems.delete(id);
      const card = button.closest('.poem-card');
      button.classList.toggle('liked', result.liked);
      button.innerHTML = `${result.liked ? '♥' : '♡'} <strong>${result.like_count}</strong> apresiasi`;
    } catch (error) { notify(error.message, true); }
  }
}

async function logout() {
  try {
    await fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' });
  } finally {
    state.token = '';
    state.user = null;
    state.likedPoems.clear();
    sessionStorage.removeItem('poetry_token');
    sessionStorage.removeItem('poetry_user');
    updateAccountUI();
    notify('Kamu sudah keluar dari akun.');
    setView('explore');
  }
}

$('#login-open').addEventListener('click', () => openAuth('login'));
$('#logout-button').addEventListener('click', logout);
$('#auth-form').addEventListener('submit', submitAuth);
$('#poem-form').addEventListener('submit', submitPoem);
$('#switch-auth').addEventListener('click', () => openAuth($('#auth-dialog').dataset.mode === 'register' ? 'login' : 'register'));
$('#search-form').addEventListener('submit', (event) => { event.preventDefault(); runSearch($('#search-input').value); });
$('#write-open').addEventListener('click', () => openPoemDialog());
$('#write-open-mine').addEventListener('click', () => openPoemDialog());
$('#load-more').addEventListener('click', () => loadFeed(false));
$('#feed-list').addEventListener('click', handlePoemAction);
$('#mine-list').addEventListener('click', handlePoemAction);
$('#search-list').addEventListener('click', handlePoemAction);
$('#profile-content').addEventListener('click', handlePoemAction);
$$('[data-close]').forEach((button) => button.addEventListener('click', () => $(`#${button.dataset.close}`).close()));
$$('[data-view]').forEach((button) => button.addEventListener('click', () => setView(button.dataset.view)));
$$('[data-feed-sort]').forEach((button) => button.addEventListener('click', () => {
  state.feedSort = button.dataset.feedSort;
  $$('[data-feed-sort]').forEach((tab) => tab.classList.toggle('active', tab === button));
  loadFeed(true);
}));

async function initializeApp() {
  if (!state.token) await refreshSession();
  updateAccountUI();
  await loadFeed(true);
}

initializeApp();
