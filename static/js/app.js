/**
 * Lugeja - Control Plane Dashboard JavaScript
 * Material Design 3, Headless MCP Server Haldus ja Uudistemootor
 */

document.addEventListener('DOMContentLoaded', () => {
  // Olek (State)
  let currentUser = null;
  let sourcesData = [];
  let keywordsData = [];
  let readLaterData = [];
  let adminUsersData = [];
  let adminUsersRequestSeq = 0;
  let diagnosticsData = null;
  let mcpToken = '';
  let activeResetToken = window.INITIAL_RESET_TOKEN || null;
  let systemHasUsers = true;
  let isRefreshing = false;
  let refreshPollTimer = null;
  let pendingDeleteSourceId = null;
  let pendingAdminDeleteUserId = null;
  let pendingAdminDeleteUsername = '';
  let isDeletingAdminUser = false;

  // DOM elemendid
  const btnRefresh = document.getElementById('btnRefresh');
  const refreshIcon = document.getElementById('refreshIcon');
  const btnUserMenu = document.getElementById('btnUserMenu');

  // Metrikate elemendid
  const metricSourcesCount = document.getElementById('metricSourcesCount');
  const metricUnreadCount = document.getElementById('metricUnreadCount');
  const metricReadLaterCount = document.getElementById('metricReadLaterCount');
  const metricLastPolled = document.getElementById('metricLastPolled');
  const metricDbInfo = document.getElementById('metricDbInfo');

  // Administraatori registreeritud kontode ülevaade
  const sectionAdminUsers = document.getElementById('sectionAdminUsers');
  const adminUsersHeader = document.getElementById('adminUsersHeader');
  const btnToggleAdminUsers = document.getElementById('btnToggleAdminUsers');
  const btnRefreshAdminUsers = document.getElementById('btnRefreshAdminUsers');
  const adminUsersRefreshIcon = document.getElementById('adminUsersRefreshIcon');
  const adminUsersCountBadge = document.getElementById('adminUsersCountBadge');
  const adminStatTotalUsers = document.getElementById('adminStatTotalUsers');
  const adminStatAdminCount = document.getElementById('adminStatAdminCount');
  const adminStatMcpActive = document.getElementById('adminStatMcpActive');
  const adminStatTotalSources = document.getElementById('adminStatTotalSources');
  const adminUsersSearchInput = document.getElementById('adminUsersSearchInput');
  const adminUsersTableBody = document.getElementById('adminUsersTableBody');

  // Allikate haldus
  const sourcesTableBadge = document.getElementById('sourcesTableBadge');
  const sourcesTableBody = document.getElementById('sourcesTableBody');
  const sourcesSearchInput = document.getElementById('sourcesSearchInput');
  const btnOpenAddSource = document.getElementById('btnOpenAddSource');
  const btnExportOpml = document.getElementById('btnExportOpml');
  const btnImportOpml = document.getElementById('btnImportOpml');
  const opmlFileInput = document.getElementById('opmlFileInput');

  // Märksõnade filter
  const keywordsCountBadge = document.getElementById('keywordsCountBadge');
  const keywordInlineForm = document.getElementById('keywordInlineForm');
  const keywordInput = document.getElementById('keywordInput');
  const keywordChipsContainer = document.getElementById('keywordChipsContainer');
  const btnExportKeywords = document.getElementById('btnExportKeywords');
  const btnOpenImportKeywords = document.getElementById('btnOpenImportKeywords');

  // Loe hiljem
  const readLaterCountBadge = document.getElementById('readLaterCountBadge');
  const readLaterTableBody = document.getElementById('readLaterTableBody');

  // MCP seadistus
  const btnPingMcp = document.getElementById('btnPingMcp');
  const btnPingMcpText = document.getElementById('btnPingMcpText');
  const mcpServerUrl = document.getElementById('mcpServerUrl');
  const mcpClientId = document.getElementById('mcpClientId');
  const mcpApiKey = document.getElementById('mcpApiKey');
  const btnToggleApiKey = document.getElementById('btnToggleApiKey');
  const mcpTokenUrl = document.getElementById('mcpTokenUrl');
  const btnRegenerateToken = document.getElementById('btnRegenerateToken');
  const btnCopyClaudeSnippet = document.getElementById('btnCopyClaudeSnippet');
  const claudeSnippet = document.getElementById('claudeSnippet');

  // Viimased artiklid
  const recentArticlesBadge = document.getElementById('recentArticlesBadge');
  const recentArticlesTableBody = document.getElementById('recentArticlesTableBody');

  // Modaalid
  const addSourceModal = document.getElementById('addSourceModal');
  const btnCloseAddSource = document.getElementById('btnCloseAddSource');
  const btnCancelAddSource = document.getElementById('btnCancelAddSource');
  const addSourceForm = document.getElementById('addSourceForm');
  const sourceUrlInput = document.getElementById('sourceUrl');
  const sourceNameInput = document.getElementById('sourceName');
  const sourceTagsInput = document.getElementById('sourceTags');
  const addSourceErrorBanner = document.getElementById('addSourceErrorBanner');
  const btnSubmitSource = document.getElementById('btnSubmitSource');

  const editSourceModal = document.getElementById('editSourceModal');
  const btnCloseEditSource = document.getElementById('btnCloseEditSource');
  const btnCancelEditSource = document.getElementById('btnCancelEditSource');
  const editSourceForm = document.getElementById('editSourceForm');
  const editSourceId = document.getElementById('editSourceId');
  const editSourceName = document.getElementById('editSourceName');
  const editSourceUrl = document.getElementById('editSourceUrl');
  const editSourceTags = document.getElementById('editSourceTags');
  const editSourceErrorBanner = document.getElementById('editSourceErrorBanner');
  const btnSubmitEditSource = document.getElementById('btnSubmitEditSource');

  const deleteSourceModal = document.getElementById('deleteSourceModal');
  const deleteSourceName = document.getElementById('deleteSourceName');
  const btnCloseDeleteModal = document.getElementById('btnCloseDeleteModal');
  const btnCancelDeleteSource = document.getElementById('btnCancelDeleteSource');
  const btnConfirmDeleteSource = document.getElementById('btnConfirmDeleteSource');

  const importKeywordsModal = document.getElementById('importKeywordsModal');
  const btnCloseImportKeywords = document.getElementById('btnCloseImportKeywords');
  const btnCancelImportKeywords = document.getElementById('btnCancelImportKeywords');
  const btnSubmitImportKeywords = document.getElementById('btnSubmitImportKeywords');
  const keywordsFileInput = document.getElementById('keywordsFileInput');
  const keywordsPasteText = document.getElementById('keywordsPasteText');

  const userProfileModal = document.getElementById('userProfileModal');
  const btnCloseUserProfileModal = document.getElementById('btnCloseUserProfileModal');
  const userProfileAvatarInitial = document.getElementById('userProfileAvatarInitial');
  const userProfileUsername = document.getElementById('userProfileUsername');
  const userProfileRoleBadge = document.getElementById('userProfileRoleBadge');
  const userProfileCreated = document.getElementById('userProfileCreated');
  const userProfileEmailVal = document.getElementById('userProfileEmailVal');
  const btnOpenEditEmail = document.getElementById('btnOpenEditEmail');
  const profileEmailEditForm = document.getElementById('profileEmailEditForm');
  const profileEmailInput = document.getElementById('profileEmailInput');
  const btnCancelProfileEmail = document.getElementById('btnCancelProfileEmail');
  const btnLogout = document.getElementById('btnLogout');
  const btnOpenDeleteAccountModal = document.getElementById('btnOpenDeleteAccountModal');

  const deleteAccountModal = document.getElementById('deleteAccountModal');
  const deleteAccountUsername = document.getElementById('deleteAccountUsername');
  const btnCloseDeleteAccountModal = document.getElementById('btnCloseDeleteAccountModal');
  const btnCancelDeleteAccount = document.getElementById('btnCancelDeleteAccount');
  const btnConfirmDeleteAccount = document.getElementById('btnConfirmDeleteAccount');

  const adminDeleteUserModal = document.getElementById('adminDeleteUserModal');
  const adminDeleteUserName = document.getElementById('adminDeleteUserName');
  const btnCloseAdminDeleteUserModal = document.getElementById('btnCloseAdminDeleteUserModal');
  const btnCancelAdminDeleteUser = document.getElementById('btnCancelAdminDeleteUser');
  const btnConfirmAdminDeleteUser = document.getElementById('btnConfirmAdminDeleteUser');

  // Autentimine
  const authOverlay = document.getElementById('authOverlay');
  const tabLogin = document.getElementById('tabLogin');
  const tabRegister = document.getElementById('tabRegister');
  const loginForm = document.getElementById('loginForm');
  const registerForm = document.getElementById('registerForm');
  const forgotPasswordForm = document.getElementById('forgotPasswordForm');
  const resetPasswordForm = document.getElementById('resetPasswordForm');
  const authErrorBanner = document.getElementById('authErrorBanner');
  const authSuccessBanner = document.getElementById('authSuccessBanner');
  const authAdminHint = document.getElementById('authAdminHint');
  const btnForgotPassword = document.getElementById('btnForgotPassword');
  const btnBackToLoginFromForgot = document.getElementById('btnBackToLoginFromForgot');
  const btnBackToLoginFromReset = document.getElementById('btnBackToLoginFromReset');

  // ============================================================================
  // Abifunktsioonid (Helpers)
  // ============================================================================

  function escapeHtml(str) {
    if (!str) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  function showToast(message, type = 'success', durationMs = null) {
    const container = document.getElementById('toastContainer');
    if (!container) return;
    const toast = document.createElement('div');
    toast.className = `toast toast-${type}`;
    toast.textContent = message;
    container.appendChild(toast);
    const timeout = durationMs || (type === 'warning' ? 5500 : 3500);
    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transform = 'translateY(10px)';
      toast.style.transition = 'all 0.3s ease';
      setTimeout(() => toast.remove(), 300);
    }, timeout);
  }

  function openModal(modalEl) {
    if (!modalEl) return;
    modalEl.classList.add('active');
    modalEl.setAttribute('aria-hidden', 'false');
    document.body.style.overflow = 'hidden';
  }

  function closeModal(modalEl) {
    if (!modalEl) return;
    modalEl.classList.remove('active');
    modalEl.setAttribute('aria-hidden', 'true');
    if (document.querySelectorAll('.modal-backdrop.active').length === 0) {
      document.body.style.overflow = '';
    }
  }

  function setupCollapsibleSection({
    sectionEl,
    headerEl,
    toggleBtnEl,
    storageKey,
    defaultCollapsed = false,
    ignoreSelector = null,
    expandTitle = 'Ava vaade',
    collapseTitle = 'Peida vaade'
  }) {
    if (!sectionEl) {
      return { setCollapsed: () => {}, toggle: () => {} };
    }

    function setCollapsed(collapsed, save = true) {
      if (collapsed) {
        sectionEl.classList.add('is-collapsed');
        if (toggleBtnEl) {
          toggleBtnEl.setAttribute('aria-expanded', 'false');
          toggleBtnEl.setAttribute('title', expandTitle);
        }
      } else {
        sectionEl.classList.remove('is-collapsed');
        if (toggleBtnEl) {
          toggleBtnEl.setAttribute('aria-expanded', 'true');
          toggleBtnEl.setAttribute('title', collapseTitle);
        }
      }
      if (save && storageKey) {
        try {
          localStorage.setItem(storageKey, collapsed ? 'true' : 'false');
        } catch (e) { }
      }
    }

    function toggle() {
      setCollapsed(!sectionEl.classList.contains('is-collapsed'), true);
    }

    if (headerEl) {
      headerEl.addEventListener('click', (e) => {
        if (e.target.closest('a')) return;
        const clickedBtn = e.target.closest('button');
        if (clickedBtn && clickedBtn !== toggleBtnEl) return;
        if (ignoreSelector && e.target.closest(ignoreSelector)) return;
        toggle();
      });
    }
    if (toggleBtnEl && (!headerEl || !headerEl.contains(toggleBtnEl))) {
      toggleBtnEl.addEventListener('click', toggle);
    }

    let initialCollapsed = defaultCollapsed;
    if (storageKey) {
      try {
        const saved = localStorage.getItem(storageKey);
        if (saved === 'true' || saved === 'false') {
          initialCollapsed = (saved === 'true');
        }
      } catch (e) { }
    }
    setCollapsed(initialCollapsed, false);

    return { setCollapsed, toggle };
  }

  // Sulge modaal taustale vajutades
  document.querySelectorAll('.modal-backdrop').forEach(modal => {
    modal.addEventListener('click', (e) => {
      if (e.target === modal) {
        if (modal === adminDeleteUserModal) {
          closeAdminDeleteUserModal();
        } else {
          closeModal(modal);
        }
      }
    });
  });

  // ============================================================================
  // Autentimine ja Seanss
  // ============================================================================

  async function checkAuth() {
    if (activeResetToken) {
      showAuthOverlay('reset');
      return false;
    }
    try {
      const res = await fetch('/api/auth/me');
      const data = await res.json();
      if (data && data.authenticated && data.user) {
        currentUser = data.user;
        updateUserUI();
        hideAuthOverlay();
        return true;
      }
      if (data && data.has_users !== undefined) {
        systemHasUsers = Boolean(data.has_users);
      }
    } catch (e) {
      console.warn('Viga autentimise kontrollil:', e);
    }
    currentUser = null;
    if (btnUserMenu) btnUserMenu.title = 'Kasutajakonto';
    showAuthOverlay(systemHasUsers ? 'login' : 'register');
    return false;
  }

  function showAuthOverlay(tab = 'login') {
    if (!authOverlay) return;
    document.querySelectorAll('.modal-backdrop.active').forEach(closeModal);
    authOverlay.style.display = 'flex';
    clearAuthErrors();

    if (tab === 'login') {
      tabLogin.classList.add('active');
      tabRegister.classList.remove('active');
      loginForm.style.display = 'flex';
      registerForm.style.display = 'none';
      forgotPasswordForm.style.display = 'none';
      resetPasswordForm.style.display = 'none';
    } else if (tab === 'register') {
      tabRegister.classList.add('active');
      tabLogin.classList.remove('active');
      registerForm.style.display = 'flex';
      loginForm.style.display = 'none';
      forgotPasswordForm.style.display = 'none';
      resetPasswordForm.style.display = 'none';
      if (authAdminHint) {
        authAdminHint.style.display = systemHasUsers ? 'none' : 'flex';
      }
    } else if (tab === 'forgot') {
      forgotPasswordForm.style.display = 'flex';
      loginForm.style.display = 'none';
      registerForm.style.display = 'none';
      resetPasswordForm.style.display = 'none';
    } else if (tab === 'reset') {
      resetPasswordForm.style.display = 'flex';
      loginForm.style.display = 'none';
      registerForm.style.display = 'none';
      forgotPasswordForm.style.display = 'none';
    }
  }

  function hideAuthOverlay() {
    document.querySelectorAll('.modal-backdrop.active').forEach(closeModal);
    if (authOverlay) authOverlay.style.display = 'none';
  }

  function clearAuthErrors() {
    if (authErrorBanner) authErrorBanner.style.display = 'none';
    if (authSuccessBanner) authSuccessBanner.style.display = 'none';
    document.querySelectorAll('.field-error-msg').forEach(el => el.style.display = 'none');
  }

  function setAuthError(msg) {
    if (!authErrorBanner) return;
    authErrorBanner.textContent = msg;
    authErrorBanner.style.display = 'block';
  }

  function setAuthSuccess(msg) {
    if (!authSuccessBanner) return;
    authSuccessBanner.textContent = msg;
    authSuccessBanner.style.display = 'block';
  }

  function updateUserUI() {
    if (!currentUser) return;
    const initial = (currentUser.username || 'K').charAt(0).toUpperCase();
    if (btnUserMenu) btnUserMenu.title = `Kasutajakonto (${currentUser.username})`;
    if (userProfileAvatarInitial) userProfileAvatarInitial.textContent = initial;
    if (userProfileUsername) userProfileUsername.textContent = currentUser.username;
    if (userProfileRoleBadge) {
      userProfileRoleBadge.textContent = currentUser.is_admin ? 'Admin' : 'Kasutaja';
      userProfileRoleBadge.classList.toggle('badge-role-admin', Boolean(currentUser.is_admin));
    }
    if (sectionAdminUsers) {
      if (currentUser.is_admin) {
        sectionAdminUsers.style.display = '';
      } else {
        resetAdminUsersUI();
      }
    }
    if (btnOpenDeleteAccountModal) {
      btnOpenDeleteAccountModal.style.display = currentUser.is_admin ? 'none' : 'inline-flex';
    }
    if (userProfileEmailVal) {
      userProfileEmailVal.textContent = currentUser.email || 'Määramata';
    }
    if (userProfileCreated && currentUser.created_at) {
      userProfileCreated.textContent = `Liitunud: ${currentUser.created_at.substring(0, 10)}`;
    }
    if (mcpClientId) mcpClientId.value = currentUser.username;
  }

  // Auth sakid
  if (tabLogin) tabLogin.addEventListener('click', () => showAuthOverlay('login'));
  if (tabRegister) tabRegister.addEventListener('click', () => showAuthOverlay('register'));
  if (btnForgotPassword) btnForgotPassword.addEventListener('click', () => showAuthOverlay('forgot'));
  if (btnBackToLoginFromForgot) btnBackToLoginFromForgot.addEventListener('click', () => showAuthOverlay('login'));
  if (btnBackToLoginFromReset) btnBackToLoginFromReset.addEventListener('click', () => showAuthOverlay('login'));

  // Sisselogimine
  if (loginForm) {
    loginForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      clearAuthErrors();
      const username = document.getElementById('loginUsername').value.trim();
      const password = document.getElementById('loginPassword').value.trim();
      if (!username || !password) {
        setAuthError('Palun täida kasutajanimi ja salasõna.');
        return;
      }
      try {
        const res = await fetch('/api/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username, password })
        });
        const data = await res.json();
        if (!res.ok || !data.success) {
          setAuthError(data.error || 'Vale kasutajanimi või salasõna.');
          return;
        }
        currentUser = data.user;
        updateUserUI();
        closeModal(userProfileModal);
        document.querySelectorAll('.modal-backdrop.active').forEach(closeModal);
        hideAuthOverlay();
        showToast(`Tere tulemast tagasi, ${currentUser.username}!`);
        await loadAllDashboardData();
      } catch (err) {
        setAuthError('Ühenduse viga serveriga.');
      }
    });
  }

  // Registreerimine
  if (registerForm) {
    registerForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      clearAuthErrors();
      const username = document.getElementById('regUsername').value.trim();
      const email = document.getElementById('regEmail').value.trim();
      const password = document.getElementById('regPassword').value.trim();
      const passwordConfirm = document.getElementById('regPasswordConfirm').value.trim();

      if (!username || !password) {
        setAuthError('Kasutajanimi ja salasõna on kohustuslikud.');
        return;
      }
      if (password !== passwordConfirm) {
        setAuthError('Salasõnad ei kattu.');
        return;
      }
      try {
        const res = await fetch('/api/auth/register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ username, email, password })
        });
        const data = await res.json();
        if (!res.ok || !data.success) {
          setAuthError(data.error || 'Registreerimine ebaõnnestus.');
          return;
        }
        currentUser = data.user;
        updateUserUI();
        hideAuthOverlay();
        showToast(`Konto loodud! Tere tulemast, ${currentUser.username}!`);
        await loadAllDashboardData();
      } catch (err) {
        setAuthError('Ühenduse viga serveriga.');
      }
    });
  }

  // Parooli taastamine taotlus
  if (forgotPasswordForm) {
    forgotPasswordForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      clearAuthErrors();
      const identifier = document.getElementById('forgotIdentifier').value.trim();
      if (!identifier) {
        setAuthError('Palun sisesta kasutajanimi või e-post.');
        return;
      }
      try {
        const res = await fetch('/api/auth/forgot-password', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ identifier })
        });
        const data = await res.json();
        if (data.reset_url) {
          setAuthSuccess(`Testlink (serveris puudub SMTP): ${data.reset_url}`);
        } else {
          setAuthSuccess(data.message || 'Kui konto leiti, saadeti juhised.');
        }
      } catch (err) {
        setAuthError('Ühenduse viga serveriga.');
      }
    });
  }

  // Parooli määramine uue parooliga
  if (resetPasswordForm) {
    resetPasswordForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      clearAuthErrors();
      const newPassword = document.getElementById('resetNewPassword').value.trim();
      const confirmPassword = document.getElementById('resetNewPasswordConfirm').value.trim();
      if (!newPassword || newPassword.length < 8) {
        setAuthError('Salasõna peab olema vähemalt 8 tähemärki pikk.');
        return;
      }
      if (newPassword !== confirmPassword) {
        setAuthError('Salasõnad ei kattu.');
        return;
      }
      try {
        const res = await fetch('/api/auth/reset-password', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ token: activeResetToken, new_password: newPassword, password: newPassword })
        });
        const data = await res.json();
        if (!res.ok || !data.success) {
          setAuthError(data.error || 'Parooli muutmine ebaõnnestus.');
          return;
        }
        activeResetToken = null;
        showToast('Parool edukalt muudetud! Palun logi sisse.');
        showAuthOverlay('login');
      } catch (err) {
        setAuthError('Ühenduse viga serveriga.');
      }
    });
  }

  // Väljalogimine
  async function handleLogout() {
    closeModal(userProfileModal);
    document.querySelectorAll('.modal-backdrop.active').forEach(closeModal);
    try {
      await fetch('/api/auth/logout', { method: 'POST' });
    } catch (e) { }
    resetAdminUsersUI();
    if (btnUserMenu) btnUserMenu.title = 'Kasutajakonto';
    currentUser = null;
    showToast('Oled välja logitud.');
    showAuthOverlay('login');
  }
  if (btnLogout) btnLogout.addEventListener('click', handleLogout);

  // Kasutajakonto profiil
  if (btnUserMenu) btnUserMenu.addEventListener('click', () => openModal(userProfileModal));
  if (btnCloseUserProfileModal) btnCloseUserProfileModal.addEventListener('click', () => closeModal(userProfileModal));

  // E-posti muutmine
  if (btnOpenEditEmail) {
    btnOpenEditEmail.addEventListener('click', () => {
      profileEmailInput.value = currentUser?.email || '';
      profileEmailEditForm.style.display = 'flex';
      profileEmailInput.focus();
    });
  }
  if (btnCancelProfileEmail) {
    btnCancelProfileEmail.addEventListener('click', () => {
      profileEmailEditForm.style.display = 'none';
    });
  }
  if (profileEmailEditForm) {
    profileEmailEditForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const email = profileEmailInput.value.trim();
      try {
        const res = await fetch('/api/user/email', {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email })
        });
        const data = await res.json();
        if (!res.ok || !data.success) {
          showToast(data.error || 'E-posti salvestamine ebaõnnestus.', 'error');
          return;
        }
        if (currentUser) currentUser.email = email;
        updateUserUI();
        if (currentUser?.is_admin) loadAdminUsers();
        profileEmailEditForm.style.display = 'none';
        showToast('E-posti aadress uuendatud!');
      } catch (err) {
        showToast('Ühenduse viga e-posti uuendamisel.', 'error');
      }
    });
  }

  // Konto kustutamine
  if (btnOpenDeleteAccountModal) {
    btnOpenDeleteAccountModal.addEventListener('click', () => {
      if (currentUser?.is_admin) {
        showToast('Peakasutaja (admin) kontot ei saa kustutada!', 'error');
        return;
      }
      if (deleteAccountUsername) deleteAccountUsername.textContent = currentUser?.username || '';
      openModal(deleteAccountModal);
    });
  }
  if (btnCloseDeleteAccountModal) btnCloseDeleteAccountModal.addEventListener('click', () => closeModal(deleteAccountModal));
  if (btnCancelDeleteAccount) btnCancelDeleteAccount.addEventListener('click', () => closeModal(deleteAccountModal));
  if (btnConfirmDeleteAccount) {
    btnConfirmDeleteAccount.addEventListener('click', async () => {
      if (btnConfirmDeleteAccount.disabled) return;
      const origHtml = btnConfirmDeleteAccount.dataset.origHtml || btnConfirmDeleteAccount.innerHTML;
      btnConfirmDeleteAccount.dataset.origHtml = origHtml;
      btnConfirmDeleteAccount.disabled = true;
      btnConfirmDeleteAccount.textContent = 'Kustutan...';
      try {
        const res = await fetch('/api/auth/delete-account', { method: 'POST' });
        const data = await res.json();
        if (!res.ok || !data.success) {
          showToast(data.error || 'Konto kustutamine ebaõnnestus.', 'error');
          return;
        }
        resetAdminUsersUI();
        if (btnUserMenu) btnUserMenu.title = 'Kasutajakonto';
        closeModal(deleteAccountModal);
        closeModal(userProfileModal);
        currentUser = null;
        if (data.has_users !== undefined) {
          systemHasUsers = Boolean(data.has_users);
        }
        showToast('Sinu konto on edukalt kustutatud.');
        showAuthOverlay(systemHasUsers ? 'login' : 'register');
      } catch (err) {
        showToast('Ühenduse viga konto kustutamisel.', 'error');
      } finally {
        btnConfirmDeleteAccount.disabled = false;
        btnConfirmDeleteAccount.innerHTML = origHtml;
      }
    });
  }

  // ============================================================================
  // Andmete laadimine (Data Fetching & Rendering)
  // ============================================================================

  async function loadAllDashboardData() {
    const mcpAndAdmin = loadMcpConfig().then(() => refreshAdminUsersIfNeeded());
    await Promise.all([
      loadDiagnostics(),
      loadSources(),
      loadKeywords(),
      loadReadLater(),
      mcpAndAdmin
    ]);
  }

  // 1.5 Administraatori ülevaade: Registreeritud kontod
  function refreshAdminUsersIfNeeded() {
    return (currentUser && currentUser.is_admin) ? loadAdminUsers() : Promise.resolve();
  }

  function closeAdminDeleteUserModal({ force = false } = {}) {
    if (isDeletingAdminUser && !force) return;
    pendingAdminDeleteUserId = null;
    pendingAdminDeleteUsername = '';
    if (adminDeleteUserName) adminDeleteUserName.textContent = '';
    closeModal(adminDeleteUserModal);
  }

  function resetAdminUsersUI() {
    adminUsersRequestSeq += 1;
    adminUsersData = [];
    isDeletingAdminUser = false;
    closeAdminDeleteUserModal({ force: true });
    if (sectionAdminUsers) sectionAdminUsers.style.display = 'none';
    if (btnRefreshAdminUsers) btnRefreshAdminUsers.disabled = false;
    if (adminUsersRefreshIcon) adminUsersRefreshIcon.classList.remove('spin-animation');
    if (adminUsersCountBadge) adminUsersCountBadge.textContent = '0';
    if (adminStatTotalUsers) adminStatTotalUsers.textContent = '0';
    if (adminStatAdminCount) adminStatAdminCount.textContent = '0';
    if (adminStatMcpActive) adminStatMcpActive.textContent = '0';
    if (adminStatTotalSources) adminStatTotalSources.textContent = '0';
    if (adminUsersSearchInput) adminUsersSearchInput.value = '';
    if (adminUsersTableBody) {
      adminUsersTableBody.innerHTML = '<tr class="table-empty-row"><td colspan="8" class="table-loading-cell">Laadin registreeritud kontosid...</td></tr>';
    }
  }

  async function loadAdminUsers({ showFeedback = false } = {}) {
    if (!currentUser || !currentUser.is_admin) {
      resetAdminUsersUI();
      return;
    }
    const reqSeq = ++adminUsersRequestSeq;
    const expectedUserId = currentUser.id;
    if (sectionAdminUsers) sectionAdminUsers.style.display = '';
    if (btnRefreshAdminUsers) btnRefreshAdminUsers.disabled = true;
    if (adminUsersRefreshIcon) adminUsersRefreshIcon.classList.add('spin-animation');

    try {
      const res = await fetch('/api/admin/users');
      if (reqSeq !== adminUsersRequestSeq || !currentUser || !currentUser.is_admin || currentUser.id !== expectedUserId) {
        return;
      }
      if (res.status === 403 || res.status === 401) {
        resetAdminUsersUI();
        return;
      }
      if (!res.ok) {
        if (adminUsersData.length === 0 && adminUsersTableBody) {
          adminUsersTableBody.innerHTML = '<tr class="table-empty-row"><td colspan="8" class="table-loading-cell">Kontode ülevaate laadimine ebaõnnestus.</td></tr>';
        }
        if (showFeedback) showToast('Kontode ülevaate laadimine ebaõnnestus.', 'error');
        return;
      }
      const data = await res.json();
      if (reqSeq !== adminUsersRequestSeq || !currentUser || !currentUser.is_admin || currentUser.id !== expectedUserId) {
        return;
      }
      adminUsersData = data.users || [];

      if (adminStatTotalUsers) adminStatTotalUsers.textContent = data.total_users ?? adminUsersData.length;
      if (adminStatAdminCount) adminStatAdminCount.textContent = data.admin_count ?? 0;
      if (adminStatMcpActive) adminStatMcpActive.textContent = data.mcp_active_count ?? 0;
      if (adminStatTotalSources) adminStatTotalSources.textContent = data.total_sources_all ?? 0;

      renderAdminUsersTable();
      if (showFeedback) {
        showToast(`Kontode ülevaade värskendatud (${data.total_users ?? adminUsersData.length} kontot).`);
      }
    } catch (err) {
      if (reqSeq !== adminUsersRequestSeq || !currentUser || !currentUser.is_admin || currentUser.id !== expectedUserId) {
        return;
      }
      console.warn('Viga admin kasutajate laadimisel:', err);
      if (adminUsersData.length === 0 && adminUsersTableBody) {
        adminUsersTableBody.innerHTML = '<tr class="table-empty-row"><td colspan="8" class="table-loading-cell">Ühenduse viga kontode ülevaate laadimisel.</td></tr>';
      }
      if (showFeedback) showToast('Ühenduse viga kontode laadimisel.', 'error');
    } finally {
      if (reqSeq === adminUsersRequestSeq) {
        if (btnRefreshAdminUsers) btnRefreshAdminUsers.disabled = false;
        if (adminUsersRefreshIcon) adminUsersRefreshIcon.classList.remove('spin-animation');
      }
    }
  }

  function renderAdminUsersTable() {
    if (!adminUsersTableBody) return;
    const query = (adminUsersSearchInput ? adminUsersSearchInput.value : '').trim().toLowerCase();

    const filtered = adminUsersData.filter(u => {
      if (!query) return true;
      const roleStr = u.is_admin ? 'admin administraator' : 'kasutaja';
      return (
        (u.username || '').toLowerCase().includes(query) ||
        (u.email || '').toLowerCase().includes(query) ||
        roleStr.includes(query)
      );
    });

    if (adminUsersCountBadge) {
      adminUsersCountBadge.textContent = query
        ? `${filtered.length} / ${adminUsersData.length}`
        : `${adminUsersData.length}`;
    }

    if (filtered.length === 0) {
      const emptyMsg = adminUsersData.length === 0
        ? 'Ühtegi registreeritud kontot ei leitud.'
        : 'Otsingule vastavaid kontosid ei leitud.';
      adminUsersTableBody.innerHTML = `
        <tr class="table-empty-row"><td colspan="8" class="table-loading-cell">${emptyMsg}</td></tr>
      `;
      return;
    }

    adminUsersTableBody.innerHTML = filtered.map(u => {
      const initial = (u.username || 'K').charAt(0).toUpperCase();
      const avatarClass = u.is_admin ? 'admin-user-avatar admin-user-avatar-admin' : 'admin-user-avatar';
      const roleBadge = u.is_admin
        ? '<span class="badge-role badge-role-admin">Admin</span>'
        : '<span class="badge-role">Kasutaja</span>';
      const youLabel = u.is_current_user ? '<span class="admin-user-you">(sina)</span>' : '';

      const emailHtml = u.email
        ? `<span class="admin-email-text">${escapeHtml(u.email)}</span>`
        : '<span class="admin-email-empty">Määramata</span>';

      const mcpPill = u.has_mcp_token
        ? '<span class="status-pill status-pill-ok">Aktiivne</span>'
        : '<span class="status-pill status-pill-muted">Puudub</span>';

      const createdStr = u.created_at
        ? u.created_at.substring(0, 16).replace('T', ' ')
        : '-';
      const lastPolledSub = u.last_polled_at
        ? `<span class="admin-date-sub">Sünkro: ${escapeHtml(u.last_polled_at.substring(0, 16).replace('T', ' '))}</span>`
        : '';

      const unreadTitle = u.read_later_count > 0
        ? ` title="Loe hiljem: ${u.read_later_count}"`
        : '';

      const canDelete = !u.is_admin && !u.is_current_user;
      const actionHtml = canDelete
        ? `<button type="button" class="btn btn-danger btn-icon-sm btn-admin-delete-user" data-id="${u.id}" data-username="${escapeHtml(u.username)}" title="Kustuta kasutajakonto" aria-label="Kustuta kasutaja ${escapeHtml(u.username)}">
             <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path></svg>
           </button>`
        : '<span class="admin-protected-label" title="Administraatori kontot ei saa kustutada">Kaitstud</span>';

      return `
        <tr>
          <td class="cell-admin-user">
            <div class="admin-user-cell">
              <span class="${avatarClass}">${escapeHtml(initial)}</span>
              <div class="admin-user-meta">
                <span class="source-name-title">${escapeHtml(u.username)}</span>
                ${roleBadge}
                ${youLabel}
              </div>
            </div>
          </td>
          <td class="cell-admin-email">${emailHtml}</td>
          <td class="cell-admin-sources" style="text-align: center; font-weight: 600;">${u.sources_count}</td>
          <td class="cell-admin-unread" style="text-align: center; font-weight: 600;"${unreadTitle}>
            <span style="color: ${u.unread_count > 0 ? 'var(--md-sys-color-primary)' : 'var(--md-sys-color-outline)'}">
              ${u.unread_count}
            </span>
          </td>
          <td class="cell-admin-filters" style="text-align: center; color: var(--md-sys-color-on-surface-variant);">${u.keyword_filters_count}</td>
          <td class="cell-admin-mcp" style="text-align: center;">${mcpPill}</td>
          <td class="cell-admin-created">
            <span>${escapeHtml(createdStr)}</span>
            ${lastPolledSub}
          </td>
          <td class="cell-admin-actions" style="text-align: right; white-space: nowrap;">${actionHtml}</td>
        </tr>
      `;
    }).join('');
  }

  function openAdminDeleteUserModal(userId, username) {
    if (isDeletingAdminUser) return;
    pendingAdminDeleteUserId = userId;
    pendingAdminDeleteUsername = username || '';
    if (adminDeleteUserName) adminDeleteUserName.textContent = pendingAdminDeleteUsername;
    openModal(adminDeleteUserModal);
  }

  if (adminUsersTableBody) {
    adminUsersTableBody.addEventListener('click', (e) => {
      const btn = e.target.closest('.btn-admin-delete-user');
      if (!btn) return;
      const userId = parseInt(btn.dataset.id, 10);
      const username = btn.dataset.username || '';
      if (!Number.isFinite(userId)) return;
      openAdminDeleteUserModal(userId, username);
    });
  }

  if (btnCloseAdminDeleteUserModal) {
    btnCloseAdminDeleteUserModal.addEventListener('click', () => closeAdminDeleteUserModal());
  }
  if (btnCancelAdminDeleteUser) {
    btnCancelAdminDeleteUser.addEventListener('click', () => closeAdminDeleteUserModal());
  }

  if (btnConfirmAdminDeleteUser) {
    btnConfirmAdminDeleteUser.addEventListener('click', async () => {
      if (!pendingAdminDeleteUserId || isDeletingAdminUser || btnConfirmAdminDeleteUser.disabled) return;
      if (!currentUser || !currentUser.is_admin) {
        resetAdminUsersUI();
        return;
      }
      const targetId = pendingAdminDeleteUserId;
      const targetName = pendingAdminDeleteUsername;
      const reqSeq = adminUsersRequestSeq;
      const expectedUserId = currentUser.id;
      const origBtnHtml = btnConfirmAdminDeleteUser.dataset.origHtml || btnConfirmAdminDeleteUser.innerHTML;
      btnConfirmAdminDeleteUser.dataset.origHtml = origBtnHtml;
      isDeletingAdminUser = true;
      btnConfirmAdminDeleteUser.disabled = true;
      btnConfirmAdminDeleteUser.innerHTML = `
        <svg class="spin-animation" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <line x1="12" y1="2" x2="12" y2="6"></line>
          <line x1="12" y1="18" x2="12" y2="22"></line>
          <line x1="4.93" y1="4.93" x2="7.76" y2="7.76"></line>
          <line x1="16.24" y1="16.24" x2="19.07" y2="19.07"></line>
          <line x1="2" y1="12" x2="6" y2="12"></line>
          <line x1="18" y1="12" x2="22" y2="12"></line>
          <line x1="4.93" y1="19.07" x2="7.76" y2="16.24"></line>
          <line x1="16.24" y1="7.76" x2="19.07" y2="4.93"></line>
        </svg>
        <span>Kustutan...</span>
      `;

      try {
        const res = await fetch(`/api/admin/users/${targetId}`, { method: 'DELETE' });
        if (reqSeq !== adminUsersRequestSeq || !currentUser || !currentUser.is_admin || currentUser.id !== expectedUserId) {
          return;
        }
        const data = await res.json();
        if (reqSeq !== adminUsersRequestSeq || !currentUser || !currentUser.is_admin || currentUser.id !== expectedUserId) {
          return;
        }
        if (!res.ok || !data.success) {
          showToast(data.error || 'Kasutaja kustutamine ebaõnnestus.', 'error');
          return;
        }
        closeAdminDeleteUserModal({ force: true });
        showToast(data.message || `Kasutaja '${targetName}' edukalt kustutatud!`);
        await loadAdminUsers();
      } catch (err) {
        if (reqSeq !== adminUsersRequestSeq || !currentUser || !currentUser.is_admin || currentUser.id !== expectedUserId) {
          return;
        }
        showToast('Ühenduse viga kasutaja kustutamisel.', 'error');
      } finally {
        isDeletingAdminUser = false;
        btnConfirmAdminDeleteUser.disabled = false;
        btnConfirmAdminDeleteUser.innerHTML = origBtnHtml;
      }
    });
  }

  setupCollapsibleSection({
    sectionEl: sectionAdminUsers,
    headerEl: adminUsersHeader,
    toggleBtnEl: btnToggleAdminUsers,
    storageKey: 'lugeja_admin_users_collapsed',
    defaultCollapsed: false,
    ignoreSelector: '#btnRefreshAdminUsers',
    expandTitle: 'Ava ülevaade',
    collapseTitle: 'Peida ülevaade'
  });

  if (btnRefreshAdminUsers) {
    btnRefreshAdminUsers.addEventListener('click', (e) => {
      e.stopPropagation();
      loadAdminUsers({ showFeedback: true });
    });
  }

  if (adminUsersSearchInput) {
    adminUsersSearchInput.addEventListener('input', renderAdminUsersTable);
  }

  // 1. Diagnostika
  async function loadDiagnostics() {
    try {
      const res = await fetch('/api/diagnostics');
      if (!res.ok) return;
      diagnosticsData = await res.json();

      if (metricSourcesCount) metricSourcesCount.textContent = diagnosticsData.total_sources;
      if (metricUnreadCount) metricUnreadCount.textContent = diagnosticsData.total_unread;
      if (metricReadLaterCount) metricReadLaterCount.textContent = diagnosticsData.total_read_later;
      if (metricLastPolled) {
        metricLastPolled.textContent = diagnosticsData.last_polled_at
          ? diagnosticsData.last_polled_at.substring(0, 16).replace('T', ' ')
          : 'Pole veel';
      }
      if (metricDbInfo) {
        metricDbInfo.textContent = `Andmebaas: ${diagnosticsData.database || 'SQLite'}`;
      }

      renderRecentArticles(diagnosticsData.recent_articles || []);
    } catch (err) {
      console.warn('Viga diagnostika laadimisel:', err);
    }
  }

  function renderRecentArticles(articles) {
    if (!recentArticlesTableBody) return;
    if (recentArticlesBadge) recentArticlesBadge.textContent = articles.length;

    if (!articles || articles.length === 0) {
      recentArticlesTableBody.innerHTML = `
        <tr class="table-empty-row"><td colspan="5" class="table-loading-cell">Uudiseid pole veel sünkroonitud. Vajuta ülal nuppu "Uuenda".</td></tr>
      `;
      return;
    }

    recentArticlesTableBody.innerHTML = articles.map(art => {
      const tags = (art.source_tags || '').split(',').filter(Boolean);
      const hasTags = tags.length > 0;
      const tagsHtml = hasTags
        ? tags.map(t => `<span class="tag-badge">${escapeHtml(t.trim())}</span>`).join('')
        : '<span class="cell-placeholder">-</span>';

      const pubTime = art.published_at ? art.published_at.substring(0, 16).replace('T', ' ') : '-';
      const statusPill = art.is_read
        ? '<span class="status-pill status-pill-read">Loetud</span>'
        : '<span class="status-pill status-pill-ok">Lugemata</span>';

      return `
        <tr>
          <td class="cell-rec-title"><a href="${escapeHtml(art.url)}" target="_blank" rel="noopener noreferrer" class="source-name-title">${escapeHtml(art.title)}</a></td>
          <td class="cell-rec-source">${escapeHtml(art.source_name || '-')}</td>
          <td class="cell-rec-tags${hasTags ? '' : ' cell-empty'}">${tagsHtml}</td>
          <td class="cell-rec-date" style="white-space: nowrap; color: var(--md-sys-color-outline); font-size: 0.8rem;">${pubTime}</td>
          <td class="cell-rec-status" style="text-align: center;">${statusPill}</td>
        </tr>
      `;
    }).join('');
  }

  // 2. Allikad
  async function loadSources() {
    try {
      const res = await fetch('/api/sources');
      if (!res.ok) return;
      const data = await res.json();
      sourcesData = data.sources || [];
      renderSourcesTable();
    } catch (err) {
      console.warn('Viga allikate laadimisel:', err);
    }
  }

  function renderSourcesTable() {
    if (!sourcesTableBody) return;
    const query = (sourcesSearchInput ? sourcesSearchInput.value : '').trim().toLowerCase();

    const filtered = sourcesData.filter(s => {
      if (!query) return true;
      return (
        s.name.toLowerCase().includes(query) ||
        s.url.toLowerCase().includes(query) ||
        (s.tags && s.tags.toLowerCase().includes(query))
      );
    });

    if (sourcesTableBadge) sourcesTableBadge.textContent = `${filtered.length} / ${sourcesData.length}`;

    if (filtered.length === 0) {
      sourcesTableBody.innerHTML = `
        <tr class="table-empty-row"><td colspan="7" class="table-loading-cell">Ühtegi allikat ei leitud. Lisa uus allikas nupuga "Lisa allikas".</td></tr>
      `;
      return;
    }

    sourcesTableBody.innerHTML = filtered.map(s => {
      const tags = (s.tags || '').split(',').filter(Boolean);
      const hasTags = tags.length > 0;
      const tagsHtml = hasTags
        ? tags.map(t => `<span class="tag-badge">${escapeHtml(t.trim())}</span>`).join('')
        : '<span class="cell-placeholder" style="color: var(--md-sys-color-outline); font-size: 0.8rem;">-</span>';

      const logoImg = s.logo_url
        ? `<img src="${escapeHtml(s.logo_url)}" alt="" class="source-logo-cell" onerror="this.style.display='none'">`
        : `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M4 11a9 9 0 0 1 9 9"></path><path d="M4 4a16 16 0 0 1 16 16"></path><circle cx="5" cy="19" r="1"></circle></svg>`;

      const lastPolled = s.last_polled_at
        ? s.last_polled_at.substring(0, 16).replace('T', ' ')
        : 'Pole uuendatud';

      return `
        <tr>
          <td class="cell-source-logo" style="text-align: center;">${logoImg}</td>
          <td class="cell-source-name">
            <a href="${escapeHtml(s.url)}" target="_blank" rel="noopener noreferrer" class="source-name-title">${escapeHtml(s.name)}</a>
          </td>
          <td class="cell-source-url"><div class="source-url-text">${escapeHtml(s.url)}</div></td>
          <td class="cell-source-tags${hasTags ? '' : ' cell-empty'}">${tagsHtml}</td>
          <td class="cell-source-unread" style="text-align: center; font-weight: 600;">
            <span style="color: ${s.unread_count > 0 ? 'var(--md-sys-color-primary)' : 'var(--md-sys-color-outline)'}">
              ${s.unread_count}
            </span>
          </td>
          <td class="cell-source-polled" style="white-space: nowrap; font-size: 0.8rem; color: var(--md-sys-color-outline);">${lastPolled}</td>
          <td class="cell-source-actions" style="text-align: right; white-space: nowrap;">
            <button type="button" class="btn btn-secondary btn-icon-sm btn-edit-source" data-id="${s.id}" title="Muuda allikat" aria-label="Muuda allikat">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"></path><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"></path></svg>
            </button>
            <button type="button" class="btn btn-danger btn-icon-sm btn-delete-source" data-id="${s.id}" data-name="${escapeHtml(s.name)}" title="Kustuta allikas" aria-label="Kustuta allikas">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path></svg>
            </button>
          </td>
        </tr>
      `;
    }).join('');

    // Seome tegevusnupud
    document.querySelectorAll('.btn-edit-source').forEach(btn => {
      btn.addEventListener('click', () => {
        const id = parseInt(btn.dataset.id, 10);
        openEditSourceModal(id);
      });
    });

    document.querySelectorAll('.btn-delete-source').forEach(btn => {
      btn.addEventListener('click', () => {
        const id = parseInt(btn.dataset.id, 10);
        const name = btn.dataset.name;
        openDeleteSourceModal(id, name);
      });
    });
  }

  if (sourcesSearchInput) {
    sourcesSearchInput.addEventListener('input', renderSourcesTable);
  }

  function clearSourceBanner(bannerEl) {
    if (!bannerEl) return;
    bannerEl.style.display = 'none';
    bannerEl.className = 'modal-error-banner';
    bannerEl.innerHTML = '';
  }

  function showSourceBanner(bannerEl, data, { onUseRss, onForceSubmit, forceLabel = 'Lisa sellegipoolest' } = {}) {
    if (!bannerEl) return;
    const errMsg = (data && data.error) ? data.error : 'Toiming ebaõnnestus.';

    if (!data || !data.warning_code) {
      bannerEl.className = 'modal-error-banner';
      bannerEl.textContent = errMsg;
      bannerEl.style.display = 'block';
      return;
    }

    bannerEl.className = 'modal-warning-banner';
    const suggestedRss = data.suggested_rss_url || '';
    const rssHintHtml = suggestedRss
      ? `<div class="modal-warning-rss-hint">Leidsime samalt domeenilt toimiva üldise uudisvoo: <code>${escapeHtml(suggestedRss)}</code></div>`
      : '';

    const useRssBtnHtml = suggestedRss
      ? `<button type="button" class="btn btn-primary btn-sm btn-use-suggested-rss">Kasuta leitud uudisvoogu</button>`
      : '';
    const forceBtnHtml = data.can_force
      ? `<button type="button" class="btn btn-secondary btn-sm btn-force-source">${escapeHtml(forceLabel)}</button>`
      : '';

    bannerEl.innerHTML = `
      <div class="modal-warning-header">
        <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2">
          <path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path>
          <line x1="12" y1="9" x2="12" y2="13"></line>
          <line x1="12" y1="17" x2="12.01" y2="17"></line>
        </svg>
        <span>${escapeHtml(errMsg)}</span>
      </div>
      ${rssHintHtml}
      ${(useRssBtnHtml || forceBtnHtml) ? `<div class="modal-warning-actions">${useRssBtnHtml}${forceBtnHtml}</div>` : ''}
    `;
    bannerEl.style.display = 'flex';

    const btnUseRss = bannerEl.querySelector('.btn-use-suggested-rss');
    if (btnUseRss && onUseRss) {
      btnUseRss.addEventListener('click', () => onUseRss(suggestedRss));
    }
    const btnForce = bannerEl.querySelector('.btn-force-source');
    if (btnForce && onForceSubmit) {
      btnForce.addEventListener('click', () => onForceSubmit());
    }
  }

  // Lisa allikas
  if (btnOpenAddSource) {
    btnOpenAddSource.addEventListener('click', () => {
      addSourceForm.reset();
      clearSourceBanner(addSourceErrorBanner);
      openModal(addSourceModal);
      if (sourceUrlInput) sourceUrlInput.focus();
    });
  }
  if (sourceUrlInput) {
    sourceUrlInput.addEventListener('input', () => clearSourceBanner(addSourceErrorBanner));
  }
  if (btnCloseAddSource) btnCloseAddSource.addEventListener('click', () => closeModal(addSourceModal));
  if (btnCancelAddSource) btnCancelAddSource.addEventListener('click', () => closeModal(addSourceModal));

  async function submitAddSource({ force = false } = {}) {
    if (btnSubmitSource && btnSubmitSource.disabled) return;
    const url = (sourceUrlInput ? sourceUrlInput.value : '').trim();
    const name = (sourceNameInput ? sourceNameInput.value : '').trim();
    const tags = (sourceTagsInput ? sourceTagsInput.value : '').trim();

    if (!url) {
      showSourceBanner(addSourceErrorBanner, { error: 'Allika veebiaadress on kohustuslik!' });
      showToast('Allika veebiaadress on kohustuslik!', 'error');
      return;
    }

    clearSourceBanner(addSourceErrorBanner);

    const origBtnHtml = btnSubmitSource
      ? (btnSubmitSource.dataset.origHtml || btnSubmitSource.innerHTML)
      : '';
    if (btnSubmitSource) {
      btnSubmitSource.dataset.origHtml = origBtnHtml;
      btnSubmitSource.disabled = true;
      btnSubmitSource.innerHTML = `
        <svg class="spin-animation" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <line x1="12" y1="2" x2="12" y2="6"></line>
          <line x1="12" y1="18" x2="12" y2="22"></line>
          <line x1="4.93" y1="4.93" x2="7.76" y2="7.76"></line>
          <line x1="16.24" y1="16.24" x2="19.07" y2="19.07"></line>
          <line x1="2" y1="12" x2="6" y2="12"></line>
          <line x1="18" y1="12" x2="22" y2="12"></line>
          <line x1="4.93" y1="19.07" x2="7.76" y2="16.24"></line>
          <line x1="16.24" y1="7.76" x2="19.07" y2="4.93"></line>
        </svg>
        <span>Kontrollin ja lisan...</span>
      `;
    }

    try {
      const res = await fetch('/api/sources', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url, name, tags, force })
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        const isWarn = Boolean(data.warning_code);
        showSourceBanner(addSourceErrorBanner, data, {
          forceLabel: 'Lisa sellegipoolest',
          onUseRss: (rssUrl) => {
            if (sourceUrlInput) sourceUrlInput.value = rssUrl;
            submitAddSource({ force: false });
          },
          onForceSubmit: () => submitAddSource({ force: true })
        });
        showToast(data.error || 'Allika lisamine ebaõnnestus.', isWarn ? 'warning' : 'error');
        return;
      }
      closeModal(addSourceModal);
      showToast(`Allikas '${data.source.name}' edukalt lisatud!`);
      await Promise.all([loadSources(), loadDiagnostics(), refreshAdminUsersIfNeeded()]);
      pollUntilRefreshDone({ notifyOnComplete: false });
    } catch (err) {
      const connErr = 'Ühenduse viga allika lisamisel.';
      showSourceBanner(addSourceErrorBanner, { error: connErr });
      showToast(connErr, 'error');
    } finally {
      if (btnSubmitSource) {
        btnSubmitSource.disabled = false;
        btnSubmitSource.innerHTML = origBtnHtml;
      }
    }
  }

  if (addSourceForm) {
    addSourceForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      await submitAddSource({ force: false });
    });
  }

  // Muuda allikat
  function openEditSourceModal(id) {
    const s = sourcesData.find(x => x.id === id);
    if (!s) return;
    clearSourceBanner(editSourceErrorBanner);
    if (editSourceId) editSourceId.value = s.id;
    if (editSourceName) editSourceName.value = s.name;
    if (editSourceUrl) editSourceUrl.value = s.url;
    if (editSourceTags) editSourceTags.value = s.tags || '';
    openModal(editSourceModal);
  }
  if (editSourceUrl) {
    editSourceUrl.addEventListener('input', () => clearSourceBanner(editSourceErrorBanner));
  }
  if (btnCloseEditSource) btnCloseEditSource.addEventListener('click', () => closeModal(editSourceModal));
  if (btnCancelEditSource) btnCancelEditSource.addEventListener('click', () => closeModal(editSourceModal));

  async function submitEditSource({ force = false } = {}) {
    if (btnSubmitEditSource && btnSubmitEditSource.disabled) return;
    const id = editSourceId.value;
    const name = editSourceName.value.trim();
    const url = editSourceUrl.value.trim();
    const tags = editSourceTags.value.trim();

    if (!name || !url) {
      showSourceBanner(editSourceErrorBanner, { error: 'Nimi ja URL on kohustuslikud!' });
      showToast('Nimi ja URL on kohustuslikud!', 'error');
      return;
    }

    clearSourceBanner(editSourceErrorBanner);
    const origBtnHtml = btnSubmitEditSource
      ? (btnSubmitEditSource.dataset.origHtml || btnSubmitEditSource.innerHTML)
      : '';
    if (btnSubmitEditSource) {
      btnSubmitEditSource.dataset.origHtml = origBtnHtml;
      btnSubmitEditSource.disabled = true;
      btnSubmitEditSource.innerHTML = `
        <svg class="spin-animation" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <line x1="12" y1="2" x2="12" y2="6"></line>
          <line x1="12" y1="18" x2="12" y2="22"></line>
          <line x1="4.93" y1="4.93" x2="7.76" y2="7.76"></line>
          <line x1="16.24" y1="16.24" x2="19.07" y2="19.07"></line>
          <line x1="2" y1="12" x2="6" y2="12"></line>
          <line x1="18" y1="12" x2="22" y2="12"></line>
          <line x1="4.93" y1="19.07" x2="7.76" y2="16.24"></line>
          <line x1="16.24" y1="7.76" x2="19.07" y2="4.93"></line>
        </svg>
        <span>Salvestan...</span>
      `;
    }

    try {
      const res = await fetch(`/api/sources/${id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, url, tags, force })
      });
      const data = await res.json();
      if (!res.ok || !data.success) {
        const isWarn = Boolean(data.warning_code);
        showSourceBanner(editSourceErrorBanner, data, {
          forceLabel: 'Salvesta sellegipoolest',
          onUseRss: (rssUrl) => {
            if (editSourceUrl) editSourceUrl.value = rssUrl;
            submitEditSource({ force: false });
          },
          onForceSubmit: () => submitEditSource({ force: true })
        });
        showToast(data.error || 'Allika muutmine ebaõnnestus.', isWarn ? 'warning' : 'error');
        return;
      }
      closeModal(editSourceModal);
      showToast('Allika andmed edukalt salvestatud!');
      await Promise.all([loadSources(), loadDiagnostics()]);
      pollUntilRefreshDone({ notifyOnComplete: false });
    } catch (err) {
      const connErr = 'Ühenduse viga allika salvestamisel.';
      showSourceBanner(editSourceErrorBanner, { error: connErr });
      showToast(connErr, 'error');
    } finally {
      if (btnSubmitEditSource) {
        btnSubmitEditSource.disabled = false;
        if (origBtnHtml) btnSubmitEditSource.innerHTML = origBtnHtml;
      }
    }
  }

  if (editSourceForm) {
    editSourceForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      await submitEditSource({ force: false });
    });
  }

  // Kustuta allikas
  function openDeleteSourceModal(id, name) {
    pendingDeleteSourceId = id;
    if (deleteSourceName) deleteSourceName.textContent = name;
    openModal(deleteSourceModal);
  }
  if (btnCloseDeleteModal) btnCloseDeleteModal.addEventListener('click', () => closeModal(deleteSourceModal));
  if (btnCancelDeleteSource) btnCancelDeleteSource.addEventListener('click', () => closeModal(deleteSourceModal));

  if (btnConfirmDeleteSource) {
    btnConfirmDeleteSource.addEventListener('click', async () => {
      if (!pendingDeleteSourceId || btnConfirmDeleteSource.disabled) return;
      const origBtnHtml = btnConfirmDeleteSource.dataset.origHtml || btnConfirmDeleteSource.innerHTML;
      btnConfirmDeleteSource.dataset.origHtml = origBtnHtml;
      btnConfirmDeleteSource.disabled = true;
      btnConfirmDeleteSource.innerHTML = `
        <svg class="spin-animation" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <line x1="12" y1="2" x2="12" y2="6"></line>
          <line x1="12" y1="18" x2="12" y2="22"></line>
          <line x1="4.93" y1="4.93" x2="7.76" y2="7.76"></line>
          <line x1="16.24" y1="16.24" x2="19.07" y2="19.07"></line>
          <line x1="2" y1="12" x2="6" y2="12"></line>
          <line x1="18" y1="12" x2="22" y2="12"></line>
          <line x1="4.93" y1="19.07" x2="7.76" y2="16.24"></line>
          <line x1="16.24" y1="7.76" x2="19.07" y2="4.93"></line>
        </svg>
        <span>Kustutan...</span>
      `;

      try {
        const res = await fetch(`/api/sources/${pendingDeleteSourceId}`, { method: 'DELETE' });
        const data = await res.json();
        if (!res.ok || !data.success) {
          showToast(data.error || 'Allika kustutamine ebaõnnestus.', 'error');
          return;
        }
        closeModal(deleteSourceModal);
        showToast('Allikas ja selle uudised edukalt kustutatud!');
        await Promise.all([loadSources(), loadReadLater(), loadDiagnostics(), refreshAdminUsersIfNeeded()]);
      } catch (err) {
        showToast('Ühenduse viga allika kustutamisel.', 'error');
      } finally {
        btnConfirmDeleteSource.disabled = false;
        btnConfirmDeleteSource.innerHTML = origBtnHtml;
      }
    });
  }

  // OPML eksport ja import
  if (btnExportOpml) {
    btnExportOpml.addEventListener('click', () => {
      window.location.href = '/api/export/opml';
    });
  }

  if (btnImportOpml && opmlFileInput) {
    btnImportOpml.addEventListener('click', () => {
      opmlFileInput.value = '';
      opmlFileInput.click();
    });

    opmlFileInput.addEventListener('change', async () => {
      if (!opmlFileInput.files || opmlFileInput.files.length === 0) return;
      const file = opmlFileInput.files[0];
      const formData = new FormData();
      formData.append('file', file);

      showToast('Impordin allikaid OPML failist...');
      try {
        const res = await fetch('/api/import/opml', {
          method: 'POST',
          body: formData
        });
        const data = await res.json();
        if (!res.ok || !data.success) {
          showToast(data.error || 'OPML import ebaõnnestus.', 'error');
          return;
        }
        showToast(data.message || 'OPML edukalt imporditud!');
        await Promise.all([loadSources(), loadDiagnostics(), refreshAdminUsersIfNeeded()]);
        pollUntilRefreshDone({ notifyOnComplete: false });
      } catch (err) {
        showToast('Ühenduse viga OPML impordil.', 'error');
      }
    });
  }

  // 3. Märksõnade Must Nimekiri
  async function loadKeywords() {
    try {
      const res = await fetch('/api/filters/keywords');
      if (!res.ok) return;
      const data = await res.json();
      keywordsData = data.keywords || [];
      renderKeywords();
    } catch (err) {
      console.warn('Viga märksõnade laadimisel:', err);
    }
  }

  function renderKeywords() {
    if (keywordsCountBadge) keywordsCountBadge.textContent = keywordsData.length;
    if (!keywordChipsContainer) return;

    if (keywordsData.length === 0) {
      keywordChipsContainer.innerHTML = '<span style="color: var(--md-sys-color-outline); font-style: italic;">Must nimekiri on tühi.</span>';
      return;
    }

    keywordChipsContainer.innerHTML = keywordsData.map(kw => `
      <span class="keyword-chip">
        <span>${escapeHtml(kw.keyword)}</span>
        <button type="button" class="keyword-chip-remove" data-id="${kw.id}" title="Eemalda filter" aria-label="Eemalda filter">
          &times;
        </button>
      </span>
    `).join('');

    document.querySelectorAll('.keyword-chip-remove').forEach(btn => {
      btn.addEventListener('click', async () => {
        const id = btn.dataset.id;
        try {
          const res = await fetch(`/api/filters/keywords/${id}`, { method: 'DELETE' });
          if (res.ok) {
            showToast('Märksõna eemaldatud.');
            await Promise.all([loadKeywords(), loadSources(), loadReadLater(), loadDiagnostics(), refreshAdminUsersIfNeeded()]);
          }
        } catch (e) {
          showToast('Viga märksõna eemaldamisel.', 'error');
        }
      });
    });
  }

  if (keywordInlineForm) {
    keywordInlineForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const kw = (keywordInput ? keywordInput.value : '').trim();
      if (!kw) return;
      try {
        const res = await fetch('/api/filters/keywords', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ keyword: kw })
        });
        const data = await res.json();
        if (!res.ok || !data.success) {
          showToast(data.error || 'Viga märksõna lisamisel.', 'error');
          return;
        }
        keywordInput.value = '';
        showToast(`Märksõna "${kw}" lisatud!`);
        await Promise.all([loadKeywords(), loadSources(), loadReadLater(), loadDiagnostics(), refreshAdminUsersIfNeeded()]);
      } catch (err) {
        showToast('Ühenduse viga märksõna lisamisel.', 'error');
      }
    });
  }

  // Märksõnade eksport
  if (btnExportKeywords) {
    btnExportKeywords.addEventListener('click', () => {
      window.location.href = '/api/filters/keywords/export';
    });
  }

  // Märksõnade import
  if (btnOpenImportKeywords) {
    btnOpenImportKeywords.addEventListener('click', () => {
      if (keywordsFileInput) keywordsFileInput.value = '';
      if (keywordsPasteText) keywordsPasteText.value = '';
      openModal(importKeywordsModal);
    });
  }
  if (btnCloseImportKeywords) btnCloseImportKeywords.addEventListener('click', () => closeModal(importKeywordsModal));
  if (btnCancelImportKeywords) btnCancelImportKeywords.addEventListener('click', () => closeModal(importKeywordsModal));

  if (btnSubmitImportKeywords) {
    btnSubmitImportKeywords.addEventListener('click', async () => {
      if (btnSubmitImportKeywords.disabled) return;
      const file = keywordsFileInput?.files?.[0];
      const text = keywordsPasteText ? keywordsPasteText.value.trim() : '';

      if (!file && !text) {
        showToast('Vali fail või kleebi märksõnad tekstiaknasse!', 'error');
        return;
      }

      const origHtml = btnSubmitImportKeywords.dataset.origHtml || btnSubmitImportKeywords.innerHTML;
      btnSubmitImportKeywords.dataset.origHtml = origHtml;
      btnSubmitImportKeywords.disabled = true;

      let res;
      try {
        if (file) {
          const fd = new FormData();
          fd.append('file', file);
          res = await fetch('/api/filters/keywords/import', { method: 'POST', body: fd });
        } else {
          res = await fetch('/api/filters/keywords/import', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ text })
          });
        }
        const data = await res.json();
        if (!res.ok || !data.success) {
          showToast(data.error || 'Import ebaõnnestus.', 'error');
          return;
        }
        closeModal(importKeywordsModal);
        showToast(data.message || `Imporditi ${data.added_count} uut märksõna!`);
        await Promise.all([loadKeywords(), loadSources(), loadReadLater(), loadDiagnostics(), refreshAdminUsersIfNeeded()]);
      } catch (err) {
        showToast('Ühenduse viga märksõnade impordil.', 'error');
      } finally {
        btnSubmitImportKeywords.disabled = false;
        btnSubmitImportKeywords.innerHTML = origHtml;
      }
    });
  }

  // 4. Loe Hiljem Nimekiri
  async function loadReadLater() {
    try {
      const res = await fetch('/api/articles/read-later');
      if (!res.ok) return;
      const data = await res.json();
      readLaterData = data.articles || [];
      renderReadLater();
    } catch (err) {
      console.warn('Viga Loe hiljem laadimisel:', err);
    }
  }

  function renderReadLater() {
    if (readLaterCountBadge) readLaterCountBadge.textContent = readLaterData.length;
    if (!readLaterTableBody) return;

    if (readLaterData.length === 0) {
      readLaterTableBody.innerHTML = `
        <tr class="table-empty-row"><td colspan="4" class="table-loading-cell">'Loe hiljem' nimekiri on tühi.</td></tr>
      `;
      return;
    }

    readLaterTableBody.innerHTML = readLaterData.map(art => {
      const pubTime = art.published_at ? art.published_at.substring(0, 16).replace('T', ' ') : '-';
      return `
        <tr>
          <td class="cell-rl-title">
            <a href="${escapeHtml(art.url)}" target="_blank" rel="noopener noreferrer" class="source-name-title">
              ${escapeHtml(art.title)}
            </a>
          </td>
          <td class="cell-rl-source">${escapeHtml(art.source_name || '-')}</td>
          <td class="cell-rl-date" style="white-space: nowrap; font-size: 0.8rem; color: var(--md-sys-color-outline);">${pubTime}</td>
          <td class="cell-rl-actions" style="text-align: right;">
            <button type="button" class="btn btn-danger btn-icon-sm btn-remove-read-later" data-id="${art.id}" title="Eemalda ja kustuta andmebaasist" aria-label="Eemalda nimekirjast">
              <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"></path></svg>
            </button>
          </td>
        </tr>
      `;
    }).join('');

    document.querySelectorAll('.btn-remove-read-later').forEach(btn => {
      btn.addEventListener('click', async () => {
        const id = btn.dataset.id;
        try {
          const res = await fetch(`/api/articles/${id}/read-later`, { method: 'DELETE' });
          if (res.ok) {
            showToast('Artikkel eemaldatud Loe hiljem nimekirjast.');
            await Promise.all([loadReadLater(), loadDiagnostics(), refreshAdminUsersIfNeeded()]);
          }
        } catch (e) {
          showToast('Viga artikli eemaldamisel.', 'error');
        }
      });
    });
  }

  // 4.1 Juhtpaneeli kaartide kokkuvoltimine (Collapsible cards)
  const sectionReadLater = document.getElementById('sectionReadLater');
  const metricCardReadLater = document.getElementById('metricCardReadLater');

  setupCollapsibleSection({
    sectionEl: document.getElementById('sectionSources'),
    headerEl: document.getElementById('sourcesHeader'),
    toggleBtnEl: document.getElementById('btnToggleSources'),
    storageKey: 'lugeja_sources_collapsed',
    defaultCollapsed: false,
    expandTitle: 'Ava allikad',
    collapseTitle: 'Peida allikad'
  });

  setupCollapsibleSection({
    sectionEl: document.getElementById('sectionKeywords'),
    headerEl: document.getElementById('keywordsHeader'),
    toggleBtnEl: document.getElementById('btnToggleKeywords'),
    storageKey: 'lugeja_keywords_collapsed',
    defaultCollapsed: false,
    expandTitle: 'Ava märksõnafilter',
    collapseTitle: 'Peida märksõnafilter'
  });

  const readLaterCollapsible = setupCollapsibleSection({
    sectionEl: sectionReadLater,
    headerEl: document.getElementById('readLaterHeader'),
    toggleBtnEl: document.getElementById('btnToggleReadLater'),
    storageKey: 'lugeja_read_later_collapsed',
    defaultCollapsed: true,
    expandTitle: 'Ava nimekiri',
    collapseTitle: 'Peida nimekiri'
  });

  setupCollapsibleSection({
    sectionEl: document.getElementById('sectionMcp'),
    headerEl: document.getElementById('mcpHeader'),
    toggleBtnEl: document.getElementById('btnToggleMcp'),
    storageKey: 'lugeja_mcp_collapsed',
    defaultCollapsed: false,
    expandTitle: 'Ava MCP seadistus',
    collapseTitle: 'Peida MCP seadistus'
  });

  setupCollapsibleSection({
    sectionEl: document.getElementById('sectionRecent'),
    headerEl: document.getElementById('recentHeader'),
    toggleBtnEl: document.getElementById('btnToggleRecent'),
    storageKey: 'lugeja_recent_collapsed',
    defaultCollapsed: false,
    expandTitle: 'Ava viimased uudised',
    collapseTitle: 'Peida viimased uudised'
  });

  if (metricCardReadLater) {
    metricCardReadLater.addEventListener('click', () => {
      readLaterCollapsible.setCollapsed(false, true);
      sectionReadLater?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  }

  // 5. MCP Seadistus & Kopeerimine
  async function loadMcpConfig() {
    const origin = window.location.origin;
    if (mcpServerUrl) mcpServerUrl.value = `${origin}/mcp`;
    if (mcpTokenUrl) mcpTokenUrl.value = `${origin}/oauth/token`;

    try {
      const res = await fetch('/api/user/mcp-token');
      if (res.ok) {
        const data = await res.json();
        mcpToken = data.token || '';
        if (mcpApiKey) mcpApiKey.value = mcpToken;
        updateClaudeSnippet(mcpToken);
      }
    } catch (e) {
      console.warn('Viga MCP tokeni hankimisel:', e);
    }
  }

  function updateClaudeSnippet(token) {
    if (!claudeSnippet) return;
    const origin = window.location.origin;
    const jsonConfig = {
      mcpServers: {
        lugeja: {
          url: `${origin}/mcp`,
          headers: {
            Authorization: `Bearer ${token || "SINU_MCP_TOKEN"}`
          }
        }
      }
    };
    claudeSnippet.textContent = JSON.stringify(jsonConfig, null, 2);
  }

  // Kopeerimisnupud
  document.querySelectorAll('.btn-copy').forEach(btn => {
    btn.addEventListener('click', () => {
      const targetId = btn.dataset.target;
      const targetEl = document.getElementById(targetId);
      if (!targetEl) return;
      navigator.clipboard.writeText(targetEl.value).then(() => {
        const origText = btn.textContent;
        btn.textContent = 'Kopeeritud!';
        setTimeout(() => btn.textContent = origText, 1800);
      });
    });
  });

  if (btnCopyClaudeSnippet && claudeSnippet) {
    btnCopyClaudeSnippet.addEventListener('click', () => {
      navigator.clipboard.writeText(claudeSnippet.textContent).then(() => {
        btnCopyClaudeSnippet.textContent = 'Kopeeritud!';
        setTimeout(() => btnCopyClaudeSnippet.textContent = 'Kopeeri JSON', 1800);
      });
    });
  }

  // Kuva/peida API token
  if (btnToggleApiKey && mcpApiKey) {
    btnToggleApiKey.addEventListener('click', () => {
      if (mcpApiKey.type === 'password') {
        mcpApiKey.type = 'text';
        btnToggleApiKey.textContent = 'Peida';
      } else {
        mcpApiKey.type = 'password';
        btnToggleApiKey.textContent = 'Kuva';
      }
    });
  }

  // Genereeri uus token
  if (btnRegenerateToken) {
    btnRegenerateToken.addEventListener('click', async () => {
      if (!confirm('Kas soovid kindlasti genereerida uue võtme? Vana võtmega ühendused katkestatakse.')) return;
      try {
        const res = await fetch('/api/user/mcp-token', { method: 'POST' });
        const data = await res.json();
        if (data.token) {
          mcpToken = data.token;
          if (mcpApiKey) mcpApiKey.value = mcpToken;
          updateClaudeSnippet(mcpToken);
          showToast('Uus MCP ligipääsuvõti genereeritud!');
        }
      } catch (err) {
        showToast('Võtme genereerimine ebaõnnestus.', 'error');
      }
    });
  }

  // MCP Ping test
  if (btnPingMcp) {
    btnPingMcp.addEventListener('click', async () => {
      if (!mcpToken) {
        showToast('MCP token puudub. Palun logi esmalt sisse.', 'error');
        return;
      }
      btnPingMcp.disabled = true;
      if (btnPingMcpText) btnPingMcpText.textContent = 'Pärin /mcp otspunkti...';
      const startTime = performance.now();

      try {
        const res = await fetch('/mcp', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'Authorization': `Bearer ${mcpToken}`
          },
          body: JSON.stringify({
            jsonrpc: '2.0',
            id: 1,
            method: 'ping'
          })
        });

        const elapsed = Math.round(performance.now() - startTime);
        const data = await res.json();

        if (res.ok && data.result) {
          showToast(`MCP Server vastas edukalt! Reaktsiooniaeg: ${elapsed} ms.`);
        } else {
          showToast(`MCP Server vastas veaga: ${data.error?.message || res.statusText}`, 'error');
        }
      } catch (err) {
        showToast('MCP serveriga ühenduse loomine ebaõnnestus.', 'error');
      } finally {
        btnPingMcp.disabled = false;
        if (btnPingMcpText) btnPingMcpText.textContent = 'Kontrolli MCP ühendust (Ping)';
      }
    });
  }

  // 6. Uudisvoogude sünkroonimine (Käsitsi ja taustal refresh)
  function pollUntilRefreshDone({ notifyOnComplete = false } = {}) {
    if (refreshPollTimer) return;
    isRefreshing = true;
    if (refreshIcon) refreshIcon.classList.add('spin-animation');
    let attempts = 0;

    refreshPollTimer = setInterval(async () => {
      attempts += 1;
      try {
        const res = await fetch('/api/refresh/status');
        if (!res.ok || attempts > 60) {
          clearInterval(refreshPollTimer);
          refreshPollTimer = null;
          isRefreshing = false;
          if (refreshIcon) refreshIcon.classList.remove('spin-animation');
          return;
        }
        const statusData = await res.json();
        if (!statusData.is_refreshing) {
          clearInterval(refreshPollTimer);
          refreshPollTimer = null;
          isRefreshing = false;
          if (refreshIcon) refreshIcon.classList.remove('spin-animation');
          await loadAllDashboardData();
          if (notifyOnComplete) {
            const added = statusData.last_result?.new_articles;
            if (typeof added === 'number' && added > 0) {
              showToast(`Sünkroonimine valmis! Lisandus ${added} uut uudist.`);
            } else {
              showToast('Uudisvood on ajakohased!');
            }
          }
        }
      } catch (e) {
        clearInterval(refreshPollTimer);
        refreshPollTimer = null;
        isRefreshing = false;
        if (refreshIcon) refreshIcon.classList.remove('spin-animation');
      }
    }, 1500);
  }

  async function triggerRefresh() {
    if (isRefreshing) return;
    isRefreshing = true;
    if (refreshIcon) refreshIcon.classList.add('spin-animation');
    showToast('Sünkroonin uudisvooge...');

    try {
      const res = await fetch('/api/refresh', { method: 'POST' });
      const data = await res.json();
      if (data && data.no_sources) {
        isRefreshing = false;
        if (refreshIcon) refreshIcon.classList.remove('spin-animation');
        showToast(data.message || 'Ühtegi allikat pole veel lisatud.', 'warning');
        return;
      }
      if (!res.ok || (data && data.success === false)) {
        isRefreshing = false;
        if (refreshIcon) refreshIcon.classList.remove('spin-animation');
        showToast(data?.message || data?.error || 'Uudiste sünkroonimisel tekkis viga.', 'error');
        return;
      }
      if (data && data.is_refreshing) {
        pollUntilRefreshDone({ notifyOnComplete: true });
      } else {
        isRefreshing = false;
        if (refreshIcon) refreshIcon.classList.remove('spin-animation');
        await loadAllDashboardData();
      }
    } catch (err) {
      isRefreshing = false;
      if (refreshIcon) refreshIcon.classList.remove('spin-animation');
      showToast('Uudiste sünkroonimisel tekkis viga.', 'error');
    }
  }

  if (btnRefresh) {
    btnRefresh.addEventListener('click', triggerRefresh);
  }

  // Automaatne taustauuenduse kontroll iga 45 sekundi tagant
  setInterval(async () => {
    if (!currentUser || refreshPollTimer) return;
    try {
      const res = await fetch('/api/refresh/status');
      if (res.ok) {
        const data = await res.json();
        if (data.is_refreshing) {
          pollUntilRefreshDone({ notifyOnComplete: false });
        } else if (refreshIcon) {
          refreshIcon.classList.remove('spin-animation');
        }
      }
    } catch (e) { }
  }, 45000);

  // Ühekordne varasema PWA Service Workeri ja vahemälu puhastus korduvkülastajatele
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.getRegistrations()
      .then(regs => regs.forEach(reg => reg.unregister()))
      .catch(() => {});
  }
  if ('caches' in window) {
    caches.keys()
      .then(keys => Promise.all(keys.filter(k => k.startsWith('lugeja-')).map(k => caches.delete(k))))
      .catch(() => {});
  }

  // Initsialiseerimine
  checkAuth().then(authed => {
    if (authed) {
      loadAllDashboardData();
    }
  });
});
