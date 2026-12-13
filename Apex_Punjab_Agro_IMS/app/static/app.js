/* Apex Agro Spares: dependency-free client for the FastAPI backend. */
(() => {
  "use strict";

  const API = "/api";
  let cameraStream = null;
  const state = {
    role: localStorage.getItem("apex-role") === "admin" ? "admin" : "user",
    token: localStorage.getItem("apex-token") || "",
    email: localStorage.getItem("apex-email") || "",
    accounts: [],
    dealers: [],
    dealer: null,
    orders: [],
    activeOrderId: null,
    zones: [],
    selectedZoneId: null,
    previewZone: null,
    stock: [],
    stockPage: null,
    page: 1,
    query: "",
    searchMode: "text",
    matches: null,
    suggestions: [],
    selectedStock: null,
    galleryTab: "part",
    galleryIndex: 0,
    quantity: 1,
    draft: new Map(),
  };

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const escapeHtml = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
  const imageUrl = (path) => {
    if (!path) return "";
    if (/^https?:\/\//i.test(path)) return path;
    return "/" + String(path).replace(/^\/+/, "").split("/").map(encodeURIComponent).join("/");
  };

  async function request(path, options = {}) {
    const headers = new Headers(options.headers || {});
    headers.set("X-Role", state.role);
    if (state.token) headers.set("Authorization", `Bearer ${state.token}`);
    if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const response = await fetch(`${API}${path}`, { ...options, headers });
    if (response.status === 204) return null;
    const contentType = response.headers.get("content-type") || "";
    const body = contentType.includes("application/json") ? await response.json() : await response.text();
    if (!response.ok) {
      const message = body && typeof body === "object" ? body.detail || body.message : body;
      if (response.status === 401 && !path.startsWith("/auth/")) expireSession();
      throw new Error(message || `Request failed (${response.status})`);
    }
    return body;
  }

  function toast(message, isError = false) {
    const node = document.createElement("div");
    node.className = `toast${isError ? " error" : ""}`;
    node.textContent = message;
    $("#toast-region").append(node);
    window.setTimeout(() => node.remove(), 3600);
  }

  function setMessage(element, message, kind = "") {
    element.textContent = message;
    element.className = `form-message${kind ? ` ${kind}` : ""}`;
  }

  function showAuthView(view) {
    $("#auth-login-view").hidden = view !== "login";
    $("#auth-setup-view").hidden = view !== "setup";
  }

  function openAuthModal(view = "login") {
    showAuthView(view);
    $$(".auth-close").forEach((button) => { button.hidden = !state.token; });
    $("#auth-logout").hidden = !state.token;
    const modal = $("#auth-modal");
    if (!modal.open) modal.showModal();
  }

  function closeAuthModal() {
    if (!state.token) {
      toast("Set up or sign in to an account before using the inventory.", true);
      return;
    }
    $("#auth-modal").close();
  }

  function clearLocalSession() {
    state.token = "";
    state.email = "";
    state.role = "user";
    localStorage.removeItem("apex-token");
    localStorage.removeItem("apex-email");
    localStorage.setItem("apex-role", "user");
    state.dealer = null;
    state.dealers = [];
    state.orders = [];
    state.stock = [];
    state.stockPage = null;
    state.zones = [];
    state.matches = null;
    state.suggestions = [];
    state.accounts = [];
    state.selectedStock = null;
    state.activeOrderId = null;
    state.draft.clear();
    setRole("user");
    selectDealer(null);
    renderQueue();
    renderHistory();
    renderStock();
    renderAccountList();
    const adminResults = $("#admin-stock-results");
    if (adminResults) adminResults.replaceChildren();
    const managedDealers = $("#managed-dealer-list");
    if (managedDealers) managedDealers.replaceChildren();
    $("#inspector-title").textContent = "Select a part";
    $("#inspector-content").innerHTML = `<div class="inspector-blank"><span class="blank-glyph">▦</span><strong>Choose an item</strong><span>Stock details appear here when you select a part.</span></div>`;
    renderLiveMap();
  }

  function expireSession() {
    clearLocalSession();
    openAuthModal();
  }

  function setSession(session) {
    if (session.access_token) {
      state.token = session.access_token;
      localStorage.setItem("apex-token", state.token);
    }
    state.role = session.role || state.role;
    state.email = session.email || state.email;
    if (state.email) localStorage.setItem("apex-email", state.email);
    localStorage.setItem("apex-role", state.role);
    setRole(state.role);
  }

  async function loadAccountStatus() {
    try {
      const result = await request("/auth/status");
      state.accounts = result.accounts || [];
      if (result.current) {
        state.role = result.current.role;
        state.email = result.current.email;
        localStorage.setItem("apex-role", state.role);
        localStorage.setItem("apex-email", state.email);
        setRole(state.role);
      }
      renderAccountList();
      return result;
    } catch (error) {
      toast(error.message, true);
      return null;
    }
  }

  function renderAccountList() {
    const host = $("#account-list");
    if (!host) return;
    host.innerHTML = state.accounts.map((account) => `
      <div class="account-row">
        <div class="account-row-copy"><strong>${account.role === "admin" ? "Administrator" : "User · Picker"}</strong><span>${escapeHtml(account.email || "No verified email saved")}</span></div>
        <span class="account-status${account.configured ? " configured" : ""}">${account.configured ? "Configured" : "Not set up"}</span>
        <button class="button button-light button-small" type="button" data-manage-account="${account.role}">Set / reset</button>
      </div>`).join("");
  }

  async function loadSignedInData() {
    await Promise.all([loadDealers(), loadZones(), loadOrders()]);
    renderLiveMap();
  }

  async function signIn(event) {
    event.preventDefault();
    setMessage($("#auth-login-message"), "Signing in…");
    try {
      const result = await request("/auth/login", {
        method: "POST",
        body: JSON.stringify({
          role: $("#auth-login-role").value,
          email: $("#auth-login-email").value.trim(),
          password: $("#auth-login-password").value,
        }),
      });
      setSession(result);
      $("#auth-modal").close();
      $("#auth-login-password").value = "";
      await loadSignedInData();
      toast(`Signed in as ${result.role === "admin" ? "administrator" : "picker"}.`);
    } catch (error) { setMessage($("#auth-login-message"), error.message, "error"); }
  }

  function openPasswordSetup(role = state.role, email = state.email) {
    $("#auth-setup-role").value = role;
    $("#auth-setup-email").value = email || "";
    $("#auth-setup-key").value = "";
    $("#auth-setup-otp").value = "";
    $("#auth-setup-password").value = "";
    $("#auth-setup-confirm").value = "";
    setMessage($("#auth-setup-message"), "Enter a mailbox you can access, then request a verification code.");
    openAuthModal("setup");
  }

  function openPasswordReset() {
    const role = $("#auth-login-role").value;
    const email = $("#auth-login-email").value.trim();
    openPasswordSetup(role, email);
    setMessage(
      $("#auth-setup-message"),
      email
        ? "Use the saved email address for this account, then request a verification code."
        : "Enter the saved email address for this account, then request a verification code.",
    );
  }

  async function sendSetupOtp() {
    const role = $("#auth-setup-role").value;
    const email = $("#auth-setup-email").value.trim();
    const setup_key = $("#auth-setup-key").value;
    if (!email) {
      setMessage($("#auth-setup-message"), "Enter an email address first.", "error");
      return;
    }
    const button = $("#auth-send-otp");
    button.disabled = true;
    button.textContent = "Sending…";
    try {
      const result = await request("/auth/request-otp", {
        method: "POST", body: JSON.stringify({ role, email, setup_key }),
      });
      setMessage($("#auth-setup-message"), result.message || "Verification code sent. Check your email.", "success");
    } catch (error) {
      setMessage($("#auth-setup-message"), error.message, "error");
    } finally {
      button.disabled = false;
      button.textContent = "Send OTP";
    }
  }

  async function savePasswordWithOtp(event) {
    event.preventDefault();
    if ($("#auth-setup-password").value !== $("#auth-setup-confirm").value) {
      setMessage($("#auth-setup-message"), "Passwords do not match.", "error");
      return;
    }
    setMessage($("#auth-setup-message"), "Verifying code and saving password…");
    try {
      const result = await request("/auth/verify-otp", {
        method: "POST",
        body: JSON.stringify({
          role: $("#auth-setup-role").value,
          email: $("#auth-setup-email").value.trim(),
          otp: $("#auth-setup-otp").value.trim(),
          new_password: $("#auth-setup-password").value,
          setup_key: $("#auth-setup-key").value,
        }),
      });
      setSession(result);
      await loadAccountStatus();
      $("#auth-modal").close();
      $("#auth-setup-password").value = "";
      $("#auth-setup-confirm").value = "";
      $("#auth-setup-key").value = "";
      if (!state.token) throw new Error("Account was saved, but no active session was returned. Sign in to continue.");
      await loadSignedInData();
      toast("Email verified and password saved.");
    } catch (error) { setMessage($("#auth-setup-message"), error.message, "error"); }
  }

  async function signOut() {
    try { await request("/auth/logout", { method: "POST" }); } catch (_) { /* clear local credentials either way */ }
    clearLocalSession();
    openAuthModal();
  }

  function setRole(role) {
    state.role = role;
    localStorage.setItem("apex-role", role);
    const signedIn = Boolean(state.token);
    const admin = signedIn && role === "admin";
    $("#role-switch-text").textContent = signedIn ? "Account" : "Sign in";
    $("#role-label").textContent = signedIn ? `${admin ? "Admin" : "User · Picker"} · ${state.email}` : "Signed out";
    $$(".admin-tab").forEach((tab) => { tab.hidden = !admin; });
    $("#clear-history").hidden = !admin;
    if (!admin && ["stock-admin", "dealer-admin", "map-editor", "account-admin"].some((name) => $(`#tab-${name}`).classList.contains("active"))) showTab("picking");
  }

  function showTab(name) {
    if (!state.token) {
      openAuthModal();
      return;
    }
    if (["stock-admin", "dealer-admin", "map-editor", "account-admin"].includes(name) && state.role !== "admin") {
      toast("Sign in with the administrator account to open that workspace.", true);
      return;
    }
    $$(".nav-tab").forEach((tab) => tab.classList.toggle("active", tab.dataset.tab === name));
    $$(".tab-panel").forEach((panel) => panel.classList.toggle("active", panel.id === `tab-${name}`));
    if (name === "history") loadOrders();
    if (name === "stock-admin") loadAdminStockResults();
    if (name === "dealer-admin") loadManagedDealers();
    if (name === "map-editor") loadZones();
    if (name === "account-admin") loadAccountStatus();
  }

  function selectDealer(dealer) {
    if (state.dealer && dealer && state.dealer.s_no !== dealer.s_no && state.draft.size) {
      state.draft.clear();
      toast("Unsubmitted picks were cleared because the dealer changed.");
    }
    state.dealer = dealer;
    $("#dealer-picker").value = dealer ? dealer.name : "";
    $("#dealer-options").hidden = true;
    const gate = $("#dealer-gate");
    gate.classList.toggle("ready", Boolean(dealer));
    $("#gate-title").textContent = dealer ? `Picking for ${dealer.name}` : "Choose a dealer to begin";
    $("#gate-message").textContent = dealer
      ? "Search stock and collect items into a pick before adding it to the queue."
      : "Picking and stock search unlock after you select a dealer.";
    $("#stock-search").disabled = !dealer;
    $("#photo-search-button").disabled = !dealer;
    $("#camera-search-button").disabled = !dealer;
    $("#results-meta").textContent = dealer ? "35 items per page" : "Select a dealer first";
    if (dealer) loadStock(1, "");
    else {
      state.stock = [];
      state.stockPage = null;
      renderStock();
    }
    renderDraft();
  }

  function renderDealerOptions(filter = "") {
    const popover = $("#dealer-options");
    const normalized = filter.trim().toLowerCase();
    const matches = state.dealers.filter((dealer) =>
      `${dealer.name} ${dealer.ph_no || ""} ${dealer.address || ""}`.toLowerCase().includes(normalized),
    ).slice(0, 12);
    if (!matches.length) {
      popover.innerHTML = `<div class="popover-option muted">No matching dealers</div>`;
    } else {
      popover.innerHTML = matches.map((dealer) => `
        <button class="popover-option" type="button" data-dealer-id="${dealer.s_no}">
          <span>${escapeHtml(dealer.name)}</span><small>${escapeHtml(dealer.ph_no || "Dealer")}</small>
        </button>`).join("");
    }
    popover.hidden = false;
  }

  async function loadDealers() {
    state.dealers = await request("/dealers");
    renderDealerOptions("");
    $("#dealer-options").hidden = true;
    if (state.dealer) {
      const fresh = state.dealers.find((dealer) => dealer.s_no === state.dealer.s_no);
      if (fresh) selectDealer(fresh);
    }
  }

  async function loadStock(page = 1, query = state.query) {
    if (!state.dealer) return;
    state.page = page;
    state.query = query;
    state.searchMode = "text";
    state.matches = null;
    const params = new URLSearchParams({ page: String(page), page_size: "35", q: query });
    $("#results-meta").textContent = "Loading inventory…";
    try {
      state.stockPage = await request(`/stock?${params}`);
      state.stock = state.stockPage.items;
      renderStock();
    } catch (error) {
      $("#results-meta").textContent = "Inventory unavailable";
      toast(error.message, true);
    }
  }

  function displayedStock() {
    return state.matches || state.stock;
  }

  function renderStock() {
    const items = displayedStock();
    const grid = $("#stock-grid");
    $("#stock-empty").hidden = items.length > 0 || !state.dealer;
    grid.hidden = items.length === 0;
    if (!state.dealer) {
      $("#stock-empty").hidden = true;
      grid.innerHTML = "";
      $("#pagination").innerHTML = "";
      return;
    }
    grid.innerHTML = items.map((item) => {
      const partImage = item.part_images && item.part_images[0];
      const selected = state.selectedStock && state.selectedStock.s_no === item.s_no;
      return `<button class="stock-card${selected ? " selected" : ""}" type="button" data-stock-id="${item.s_no}">
        ${partImage ? `<img class="stock-thumb" src="${escapeHtml(imageUrl(partImage))}" alt="" loading="lazy">` : `<span class="stock-thumb stock-thumb-placeholder">▦</span>`}
        <span class="stock-card-copy"><strong class="stock-card-title">${escapeHtml(item.part_name)}</strong>
          <span class="stock-card-no">${escapeHtml(item.part_no)}</span>
          <span class="stock-card-meta"><span class="stock-qty">${Number(item.stock_quantity) || 0} available</span><span class="stock-location">${escapeHtml(item.location_name || "Location pending")}</span></span>
          ${item.similarity_percent !== undefined ? `<span class="similarity-badge">${Number(item.similarity_percent).toFixed(1)}% match</span>` : ""}
        </span>
      </button>`;
    }).join("");
    const page = state.stockPage;
    if (state.matches) {
      $("#results-meta").textContent = `${state.matches.length} photo matches`;
      $("#pagination").innerHTML = "";
    } else if (page) {
      $("#results-meta").textContent = `${page.total_items} parts · page ${page.page} of ${page.total_pages}`;
      renderPagination(page);
    } else {
      $("#results-meta").textContent = "0 parts";
      $("#pagination").innerHTML = "";
    }
  }

  function renderPagination(page) {
    const nav = $("#pagination");
    if (page.total_pages <= 1) { nav.innerHTML = ""; return; }
    const pages = new Set([1, page.total_pages]);
    for (let number = Math.max(1, page.page - 2); number <= Math.min(page.total_pages, page.page + 2); number += 1) pages.add(number);
    const ordered = [...pages].sort((a, b) => a - b);
    let markup = `<button class="page-button" type="button" data-page="${page.page - 1}" ${page.page <= 1 ? "disabled" : ""} aria-label="Previous page">‹</button>`;
    let previous = 0;
    for (const number of ordered) {
      if (previous && number - previous > 1) markup += `<span class="pagination-gap">…</span>`;
      markup += `<button class="page-button${number === page.page ? " current" : ""}" type="button" data-page="${number}" aria-current="${number === page.page ? "page" : "false"}">${number}</button>`;
      previous = number;
    }
    markup += `<button class="page-button" type="button" data-page="${page.page + 1}" ${page.page >= page.total_pages ? "disabled" : ""} aria-label="Next page">›</button>`;
    nav.innerHTML = markup;
  }

  let suggestTimer;
  async function showStockSuggestions(query) {
    if (!state.dealer || !query.trim()) { $("#suggestions").hidden = true; return; }
    try {
      const matches = await request(`/stock/suggest?q=${encodeURIComponent(query)}`);
      state.suggestions = matches;
      const popover = $("#suggestions");
      if (!matches.length) { popover.hidden = true; return; }
      popover.innerHTML = matches.slice(0, 8).map((item) => `
        <button class="popover-option" type="button" data-suggest-id="${item.s_no}">
          <span>${escapeHtml(item.part_name)}</span><small>${escapeHtml(item.part_no)}</small>
        </button>`).join("");
      popover.hidden = false;
    } catch (_) { $("#suggestions").hidden = true; }
  }

  async function searchByPhoto(file) {
    if (!file || !state.dealer) return;
    const form = new FormData();
    form.append("file", file);
    $("#search-feedback").textContent = "Comparing perceptual fingerprints…";
    try {
      state.matches = await request("/stock/search-by-image", { method: "POST", body: form });
      state.searchMode = "photo";
      state.stockPage = null;
      renderStock();
      $("#search-feedback").textContent = state.matches.length
        ? `Showing the closest matches for ${file.name}.`
        : "No close matches. Try another angle or a clearer photo.";
    } catch (error) {
      $("#search-feedback").textContent = "";
      toast(error.message, true);
    }
  }

  function selectStock(item) {
    state.selectedStock = item;
    state.galleryTab = "part";
    state.galleryIndex = 0;
    state.quantity = 1;
    $("#inspector-title").textContent = item.part_name;
    $("#inspector-content").innerHTML = renderInspector(item);
    $("#inspector").classList.add("open");
    $("#inspector-scrim").classList.add("visible");
    renderStock();
    renderLiveMap();
  }

  function renderInspector(item) {
    const partImages = item.part_images || [];
    const locationImages = item.location_images || [];
    const images = state.galleryTab === "part" ? partImages : locationImages;
    const image = images[state.galleryIndex] || images[0];
    const galleryName = state.galleryTab === "part" ? "Part images" : "Location images";
    const inDraft = state.draft.get(item.s_no);
    const remaining = Math.max(0, Number(item.stock_quantity) - (inDraft ? inDraft.quantity : 0));
    return `<div class="gallery">
      <div class="gallery-tabs"><button class="gallery-tab${state.galleryTab === "part" ? " active" : ""}" data-gallery="part" type="button">Part images (${partImages.length})</button><button class="gallery-tab${state.galleryTab === "location" ? " active" : ""}" data-gallery="location" type="button">Location images (${locationImages.length})</button></div>
      ${image ? `<img class="gallery-main" src="${escapeHtml(imageUrl(image))}" alt="${escapeHtml(item.part_name)} · ${galleryName}">` : `<div class="gallery-main gallery-empty">No ${galleryName.toLowerCase()} yet</div>`}
      ${images.length > 1 ? `<div class="gallery-thumbs">${images.map((path, index) => `<img class="gallery-thumb${index === state.galleryIndex ? " active" : ""}" data-gallery-index="${index}" src="${escapeHtml(imageUrl(path))}" alt="${galleryName} ${index + 1}">`).join("")}</div>` : ""}
    </div>
    <div class="item-details">
      <div class="detail-block"><small>Part number</small><strong>${escapeHtml(item.part_no)}</strong></div>
      <div class="available-stock"><strong>${Number(item.stock_quantity) || 0}</strong><small>available</small></div>
      <div class="detail-block"><small>Location</small><strong>${escapeHtml(item.location_name || "Not assigned")}</strong></div>
      <div class="detail-block"><small>Pick quantity</small><strong>Remaining ${remaining}</strong></div>
    </div>
    <div class="pick-controls">
      <div class="stepper"><button type="button" data-quantity="-1" aria-label="Decrease quantity">−</button><input id="pick-quantity" type="number" min="1" max="${Math.max(1, remaining)}" value="${state.quantity}" aria-label="Pick quantity"><button type="button" data-quantity="1" aria-label="Increase quantity">+</button></div>
      <button class="button button-primary pick-button" id="pick-item" type="button" ${remaining < 1 ? "disabled" : ""}>Pick for ${escapeHtml(state.dealer ? state.dealer.name : "Dealer")}</button>
    </div>
    ${state.role === "admin" ? `<button class="button button-light button-small admin-edit-link" id="edit-selected-stock" type="button">Edit stock details</button>` : ""}`;
  }

  function addSelectedToDraft() {
    const item = state.selectedStock;
    if (!state.dealer) { toast("Choose a dealer before picking items.", true); return; }
    if (!item) return;
    const input = $("#pick-quantity");
    const quantity = Math.max(1, Number(input && input.value) || state.quantity || 1);
    const current = state.draft.get(item.s_no)?.quantity || 0;
    if (current + quantity > Number(item.stock_quantity)) {
      toast(`Only ${Math.max(0, Number(item.stock_quantity) - current)} more available.`, true);
      return;
    }
    state.draft.set(item.s_no, { item, quantity: current + quantity, price: state.draft.get(item.s_no)?.price ?? Number(item.price ?? 0) });
    state.quantity = 1;
    renderDraft();
    $("#inspector-content").innerHTML = renderInspector(item);
    renderLiveMap();
    toast(`${quantity} × ${item.part_name} added to this pick.`);
  }

  function renderDraft() {
    const draft = $("#draft-pick");
      const entries = [...state.draft.values()];
    draft.hidden = entries.length === 0;
    $("#draft-count").textContent = String(entries.reduce((sum, entry) => sum + entry.quantity, 0));
    $("#submit-pick").textContent = state.dealer ? `Add pick for ${state.dealer.name} to queue` : "Choose a dealer first";
    $("#submit-pick").disabled = !state.dealer || !entries.length;
    $("#draft-items").innerHTML = `<div class="draft-table-head"><span>Item</span><span>Qty</span><span>Price</span><span></span></div>${entries.map(({ item, quantity, price }) => `<div class="draft-row"><span>${escapeHtml(item.part_name)}</span><span>× ${quantity}</span><input aria-label="Price for ${escapeHtml(item.part_name)}" type="number" min="0" step="0.01" value="${Number(price) || 0}" data-draft-price="${item.s_no}"><button type="button" data-remove-draft="${item.s_no}" aria-label="Remove ${escapeHtml(item.part_name)}">×</button></div>`).join("")}`;
    updateDraftTotals();
  }

  function updateDraftTotals() {
    const subtotal = [...state.draft.values()].reduce((sum, entry) => sum + entry.quantity * (Number(entry.price) || 0), 0);
    const gst = Math.max(0, Number($("#draft-gst").value) || 0);
    const tax = subtotal * gst / 100;
    $("#draft-subtotal").textContent = `₹${subtotal.toFixed(2)}`;
    $("#draft-gst-value").textContent = `₹${tax.toFixed(2)}`;
    $("#draft-total").textContent = `₹${(subtotal + tax).toFixed(2)}`;
  }

  async function submitDraft() {
    if (!state.dealer || !state.draft.size) return;
    const payload = {
      dealer_s_no: state.dealer.s_no,
      gst_percent: Number($("#draft-gst").value) || 0,
      items: [...state.draft.values()].map(({ item, quantity, price }) => ({ stock_s_no: item.s_no, quantity, unit_price: Number(price) || 0 })),
    };
    $("#submit-pick").disabled = true;
    try {
      const order = await request("/orders", { method: "POST", body: JSON.stringify(payload) });
      state.draft.clear();
      state.activeOrderId = order.order_id;
      renderDraft();
      await Promise.all([loadOrders(), loadStock(state.page, state.query)]);
      toast(`Pick #${order.order_id} added to the queue. Stock is reserved.`);
    } catch (error) {
      toast(error.message, true);
      renderDraft();
    }
  }

  async function loadOrders() {
    try {
      state.orders = await request("/orders");
      if (!state.orders.some((order) => order.order_id === state.activeOrderId && order.status === "QUEUED")) {
        state.activeOrderId = null;
      }
      renderQueue();
      renderHistory();
    } catch (error) { toast(error.message, true); }
  }

  function renderQueue() {
    const queued = state.orders.filter((order) => order.status === "QUEUED");
    $("#queue-count").textContent = String(queued.length);
    $("#mobile-queue-count").textContent = String(queued.length);
    $("#desktop-queue-count").textContent = String(queued.length);
    $("#queue-empty").hidden = queued.length > 0;
    $("#queue-list").innerHTML = queued.map((order) => {
      const selected = order.order_id === state.activeOrderId;
      const itemCount = order.items.reduce((sum, item) => sum + Number(item.quantity || 0), 0);
      const dealerName = order.dealer?.name || "Dealer";
      return `<article class="queue-card${selected ? " selected" : ""}">
        <button class="queue-card-main" type="button" data-queue-order="${order.order_id}">
          <span class="dealer-avatar">${escapeHtml(dealerName.slice(0, 1).toUpperCase())}</span>
          <span class="queue-card-copy"><strong>${escapeHtml(dealerName)}</strong><small>Pick #${order.order_id} · ${escapeHtml(formatDate(order.order_date))}</small></span>
          <span class="queue-items-count">${itemCount}</span>
        </button>
        ${selected ? `<div class="queue-expanded"><ul>${order.items.map((item) => `<li><span class="queue-item-copy"><strong>${escapeHtml(item.part_name)}</strong><small>Part no. ${escapeHtml(item.part_no || "—")} · ${escapeHtml(item.location_name || "Location pending")}</small></span><span>× ${item.quantity} · ₹${(Number(item.unit_price)||0).toFixed(2)}</span></li>`).join("")}</ul><p>Subtotal ₹${orderSubtotal(order).toFixed(2)} · GST ${Number(order.gst_percent)||0}% · Total ₹${orderTotal(order).toFixed(2)}</p><button class="button button-light button-small queue-print" type="button" data-print-order="${order.order_id}">Save PDF / Print</button><button class="queue-complete" type="button" data-complete-order="${order.order_id}">Mark order completed</button><button class="button button-danger button-small" type="button" data-cancel-order="${order.order_id}">Cancel order and restore stock</button></div>` : ""}
      </article>`;
    }).join("");
    const active = queued.find((order) => order.order_id === state.activeOrderId);
    renderLiveMap(active ? active.items : []);
  }

  function orderSubtotal(order) { return (order.items || []).reduce((sum, item) => sum + Number(item.quantity || 0) * Number(item.unit_price || 0), 0); }
  function orderTotal(order) { const subtotal = orderSubtotal(order); return subtotal + subtotal * (Number(order.gst_percent || 0) / 100); }

  function renderHistory() {
    const completed = state.orders.filter((order) => order.status !== "QUEUED");
    const host = $("#history-list");
    if (!completed.length) {
      host.innerHTML = `<div class="history-empty">Completed orders will appear here after a picker finishes the queue.</div>`;
      return;
    }
    host.innerHTML = completed.map((order) => `
      <article class="history-card">
        <div class="history-card-head"><div><strong>${escapeHtml(order.dealer?.name || "Dealer")}</strong><small>Order #${order.order_id} · ${escapeHtml(formatDate(order.order_date))}</small></div><span class="status-badge">${escapeHtml(order.status)}</span></div>
        <div class="history-items">${order.items.map((item) => `<div class="history-item"><strong>${escapeHtml(item.part_name)}</strong><small>${escapeHtml(item.part_no)}</small><small>${escapeHtml(item.location_name || "Location pending")}</small><span>× ${item.quantity} · ₹${(Number(item.unit_price)||0).toFixed(2)} each</span></div>`).join("")}</div>
        <p class="history-order-total">Subtotal ₹${orderSubtotal(order).toFixed(2)} · GST ${Number(order.gst_percent)||0}% · Total ₹${orderTotal(order).toFixed(2)}</p>
      </article>`).join("");
  }

  function formatDate(value) {
    if (!value) return "Just now";
    const date = new Date(String(value).replace(" ", "T") + (String(value).includes("Z") ? "" : "Z"));
    return Number.isNaN(date.getTime()) ? String(value) : new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }).format(date);
  }

  async function completeOrder(orderId) {
    try {
      await request(`/orders/${orderId}/complete`, { method: "POST" });
      if (state.activeOrderId === orderId) state.activeOrderId = null;
      await loadOrders();
      toast(`Order #${orderId} moved to history.`);
    } catch (error) { toast(error.message, true); }
  }

  async function cancelOrder(orderId) {
    try {
      await request(`/orders/${orderId}/cancel`, { method: "POST" });
      state.activeOrderId = null;
      await Promise.all([loadOrders(), loadStock(1, state.searchQuery)]);
      toast(`Order #${orderId} cancelled and stock restored.`);
    } catch (error) { toast(error.message, true); }
  }

  function updateStockGstPercent() {
    const base = Number($("#admin-price-without-gst").value) || 0;
    const total = Number($("#admin-price-with-gst").value) || 0;
    $("#admin-price-gst-percent").value = base ? (((total - base) / base) * 100).toFixed(2) : "0.00";
  }

  async function openCamera() {
    const modal = $("#camera-modal");
    const video = $("#camera-preview");
    setMessage($("#camera-message"), "Requesting camera access…");
    modal.showModal();
    if (!navigator.mediaDevices?.getUserMedia) {
      setMessage($("#camera-message"), "Camera access needs a secure context (HTTPS or localhost). Choose an image instead.", "error");
      return;
    }
    try {
      cameraStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } }, audio: false });
      video.srcObject = cameraStream;
      $("#camera-capture").disabled = false;
      setMessage($("#camera-message"), "Camera ready. Point it at the part and take a photo.");
    } catch (error) {
      setMessage($("#camera-message"), error.name === "NotAllowedError" ? "Camera permission was denied. Allow camera access in your browser settings or choose an image." : `Could not open the camera. ${error.message || "Choose an image instead."}`, "error");
    }
  }

  function closeCamera() {
    if (cameraStream) cameraStream.getTracks().forEach((track) => track.stop());
    cameraStream = null;
    $("#camera-preview").srcObject = null;
    $("#camera-capture").disabled = true;
    if ($("#camera-modal").open) $("#camera-modal").close();
  }

  async function captureAndSearch() {
    const video = $("#camera-preview");
    if (!video.videoWidth || !video.videoHeight) return;
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
    closeCamera();
    if (blob) searchByPhoto(new File([blob], `camera-${Date.now()}.jpg`, { type: "image/jpeg" }));
  }

  function printOrder(orderId) {
    const order = state.orders.find((entry) => entry.order_id === orderId);
    if (!order) return;
    const host = $("#print-sheet");
    host.innerHTML = `<div class="print-header"><h1>Apex Agro Spares</h1><h2>Dealer stock · Order #${order.order_id}</h2><p>Dealer: <strong>${escapeHtml(order.dealer?.name || "Dealer")}</strong></p><p>Date: ${escapeHtml(formatDate(order.order_date))}</p></div><table><thead><tr><th>Part name</th><th>Part number</th><th>Location</th><th>Qty</th><th>Price</th><th>Amount</th></tr></thead><tbody>${order.items.map((item) => `<tr><td>${escapeHtml(item.part_name)}</td><td>${escapeHtml(item.part_no || "—")}</td><td>${escapeHtml(item.location_name || "Location pending")}</td><td>${Number(item.quantity) || 0}</td><td>₹${(Number(item.unit_price)||0).toFixed(2)}</td><td>₹${(Number(item.quantity||0)*Number(item.unit_price||0)).toFixed(2)}</td></tr>`).join("")}</tbody></table><div class="print-totals"><p>Subtotal: ₹${orderSubtotal(order).toFixed(2)}</p><p>GST (${Number(order.gst_percent)||0}%): ₹${(orderTotal(order)-orderSubtotal(order)).toFixed(2)}</p><h3>Total: ₹${orderTotal(order).toFixed(2)}</h3></div>`;
    host.hidden = false;
    document.body.classList.add("printing-slip");
    window.print();
    document.body.classList.remove("printing-slip");
    host.hidden = true;
  }

  function zoneForLocation(location) {
    if (!location) return null;
    const target = String(location).toLowerCase().replace(/[_\s]+/g, "-");
    return state.zones.find((zone) => {
      const code = zone.zone_code.toLowerCase();
      const label = zone.label.toLowerCase();
      return target === code || target === label || target.includes(code) || code.includes(target) || label.includes(target);
    }) || null;
  }

  function renderFloorMap(container, options = {}) {
    if (!container) return;
    const { interactive = false, selectedZoneId = null, queueItems = [], selectedLocation = "" } = options;
    const counts = new Map();
    queueItems.forEach((item) => {
      const zone = zoneForLocation(item.location_name);
      if (zone) counts.set(zone.zone_id, (counts.get(zone.zone_id) || 0) + Number(item.quantity || 1));
    });
    const selectedZone = zoneForLocation(selectedLocation);
    let zonesToDraw = state.zones;
    if (interactive && state.previewZone && !state.zones.some((zone) => zone.zone_id === state.previewZone.zone_id)) {
      zonesToDraw = [...state.zones, state.previewZone];
    }
    container.innerHTML = zonesToDraw.map((zone) => {
      const count = counts.get(zone.zone_id) || 0;
      const selected = zone.zone_id === selectedZoneId || (selectedZone && zone.zone_id === selectedZone.zone_id);
      const preview = interactive && state.previewZone && state.previewZone.zone_id === zone.zone_id ? state.previewZone : zone;
      const tag = interactive ? "button" : "div";
      const role = interactive ? `type="button" data-zone-id="${zone.zone_id}"` : "";
      const selectedInEditor = interactive && (zone.zone_id === selectedZoneId || zone.zone_id === "new-preview");
      return `<${tag} class="map-zone${selected ? " is-active" : ""}${count ? " has-queue" : ""}${selectedInEditor ? " selected-zone" : ""}" ${role} style="left:${Number(preview.x_pct)}%;top:${Number(preview.y_pct)}%;width:${Number(preview.w_pct)}%;height:${Number(preview.h_pct)}%;background:${escapeHtml(preview.color || "#e2e8f0")}" title="${escapeHtml(zone.label)} · ${escapeHtml(zone.region)}">
        <span class="map-zone-label">${escapeHtml(preview.label)}</span>${count ? `<span class="map-zone-count">${count} item${count === 1 ? "" : "s"}</span>` : ""}
      </${tag}>`;
    }).join("");
  }

  function renderLiveMap(queueItems = null) {
    if (queueItems === null) {
      const activeOrder = state.orders.find((order) => order.order_id === state.activeOrderId && order.status === "QUEUED");
      queueItems = activeOrder ? activeOrder.items : [];
    }
    renderFloorMap($("#live-floor-map"), {
      queueItems,
      selectedLocation: state.selectedStock?.location_name || "",
    });
  }

  async function loadZones() {
    try {
      state.zones = await request("/warehouse/zones");
      renderLiveMap();
      renderFloorMap($("#editor-floor-map"), { interactive: true, selectedZoneId: state.selectedZoneId });
      renderZoneList();
    } catch (error) { toast(error.message, true); }
  }

  function renderZoneList() {
    $("#zone-list").innerHTML = state.zones.map((zone) => `<button class="zone-list-item${zone.zone_id === state.selectedZoneId ? " selected" : ""}" type="button" data-zone-list-id="${zone.zone_id}"><i class="zone-swatch" style="background:${escapeHtml(zone.color)}"></i><strong>${escapeHtml(zone.label)}</strong><small>${escapeHtml(zone.region)}</small></button>`).join("");
  }

  function populateZoneForm(zone) {
    state.selectedZoneId = zone?.zone_id ?? null;
    state.previewZone = zone ? { ...zone } : {
      zone_id: "new-preview", zone_code: "NEW-PARTITION", label: "New warehouse partition",
      region: "CENTRAL", x_pct: 38, y_pct: 40, w_pct: 24, h_pct: 20, color: "#cdebd7",
    };
    $("#zone-edit-id").value = zone?.zone_id ?? "";
    $("#zone-code").value = zone?.zone_code ?? "NEW-PARTITION";
    $("#zone-label").value = zone?.label ?? "New warehouse partition";
    $("#zone-region").value = zone?.region ?? "CENTRAL";
    $("#zone-x").value = zone?.x_pct ?? 38;
    $("#zone-y").value = zone?.y_pct ?? 40;
    $("#zone-w").value = zone?.w_pct ?? 24;
    $("#zone-h").value = zone?.h_pct ?? 20;
    $("#zone-color").value = zone?.color ?? "#cdebd7";
    $("#zone-form-title").textContent = zone ? zone.label : "New partition";
    $("#zone-delete").hidden = !zone;
    setMessage($("#zone-message"), "");
    renderFloorMap($("#editor-floor-map"), { interactive: true, selectedZoneId: state.selectedZoneId });
    renderZoneList();
  }

  function readZoneForm() {
    return {
      zone_code: $("#zone-code").value.trim(),
      label: $("#zone-label").value.trim(),
      region: $("#zone-region").value,
      x_pct: Number($("#zone-x").value),
      y_pct: Number($("#zone-y").value),
      w_pct: Number($("#zone-w").value),
      h_pct: Number($("#zone-h").value),
      color: $("#zone-color").value,
    };
  }

  function previewZoneForm() {
    if (!state.previewZone) state.previewZone = { zone_id: state.selectedZoneId };
    state.previewZone = { ...state.previewZone, ...readZoneForm() };
    renderFloorMap($("#editor-floor-map"), { interactive: true, selectedZoneId: state.selectedZoneId });
  }

  async function saveZone(event) {
    event.preventDefault();
    const id = $("#zone-edit-id").value;
    try {
      const result = await request(id ? `/warehouse/zones/${id}` : "/warehouse/zones", {
        method: id ? "PUT" : "POST", body: JSON.stringify(readZoneForm()),
      });
      await loadZones();
      populateZoneForm(result);
      setMessage($("#zone-message"), "Layout saved.", "success");
      toast("Warehouse layout saved.");
    } catch (error) { setMessage($("#zone-message"), error.message, "error"); }
  }

  async function deleteZone() {
    const id = $("#zone-edit-id").value;
    if (!id) return;
    try {
      await request(`/warehouse/zones/${id}`, { method: "DELETE" });
      await loadZones();
      populateZoneForm(null);
      toast("Partition removed.");
    } catch (error) { setMessage($("#zone-message"), error.message, "error"); }
  }

  let adminSearchTimer;
  async function loadAdminStockResults(query = $("#admin-stock-search").value) {
    if (state.role !== "admin") return;
    const host = $("#admin-stock-results");
    if (!query.trim()) { host.innerHTML = ""; return; }
    try {
      const items = await request(`/stock/suggest?q=${encodeURIComponent(query)}`);
      host.innerHTML = items.map((item) => `<div class="admin-stock-row"><strong>${escapeHtml(item.part_name)} · ${escapeHtml(item.part_no)}</strong><small>${item.stock_quantity} in stock · ₹${(Number(item.price)||0).toFixed(2)}</small><button class="button button-light button-small" type="button" data-admin-edit="${item.s_no}">Edit</button><button class="button button-danger button-small" type="button" data-admin-delete="${item.s_no}">Delete</button></div>`).join("");
    } catch (error) { host.textContent = error.message; }
  }

  async function deleteStockItem(id) {
    if (!window.confirm("Delete this stock item and its uploaded images?")) return;
    try {
      await request(`/stock/${id}`, { method: "DELETE" });
      if (state.selectedStock?.s_no === Number(id)) {
        state.selectedStock = null;
        $("#inspector-title").textContent = "Select a part";
        $("#inspector-content").innerHTML = `<div class="inspector-blank"><span class="blank-glyph">▦</span><strong>Part deleted</strong><span>Choose another stock card to inspect details.</span></div>`;
      }
      await Promise.all([loadAdminStockResults(), loadStock(state.page, state.query)]);
      toast("Stock item deleted.");
    } catch (error) { toast(error.message, true); }
  }

  function populateStockForm(item) {
    $("#stock-edit-id").value = item?.s_no ?? "";
    $("#admin-part-name").value = item?.part_name ?? "";
    $("#admin-part-no").value = item?.part_no ?? "";
    $("#admin-quantity").value = item?.stock_quantity ?? 0;
    $("#admin-price-with-gst").value = item?.with_gst_price ?? item?.price ?? 0;
    $("#admin-price-without-gst").value = item?.without_gst_price ?? 0;
    updateStockGstPercent();
    $("#admin-location").value = item?.location_name ?? "";
    $("#admin-part-images").value = "";
    $("#admin-location-images").value = "";
    $("#stock-form-title").textContent = item ? `Edit ${item.part_no}` : "Add stock item";
    $("#stock-save-button").textContent = item ? "Save changes" : "Save stock item";
    setMessage($("#stock-form-message"), "");
  }

  async function editStockById(id) {
    try {
      const item = await request(`/stock/${id}`);
      populateStockForm(item);
      document.querySelector(".stock-editor-card").scrollIntoView({ behavior: "smooth", block: "start" });
      $("#admin-part-name").focus({ preventScroll: true });
    } catch (error) { toast(error.message, true); }
  }

  async function saveStock(event) {
    event.preventDefault();
    const id = $("#stock-edit-id").value;
    const partName = $("#admin-part-name").value.trim();
    const partNo = $("#admin-part-no").value.trim();
    const quantity = Number($("#admin-quantity").value);
    const withGst = Number($("#admin-price-with-gst").value);
    const withoutGst = Number($("#admin-price-without-gst").value);

    if (!partName || !partNo) {
      setMessage($("#stock-form-message"), "Part name and part number are required.", "error");
      return;
    }
    if (!Number.isInteger(quantity) || quantity < 0) {
      setMessage($("#stock-form-message"), "Available quantity must be a non-negative whole number.", "error");
      return;
    }
    if (![withGst, withoutGst].every((value) => Number.isFinite(value) && value >= 0)) {
      setMessage($("#stock-form-message"), "Prices must be non-negative numbers.", "error");
      return;
    }

    const payload = {
      part_name: partName,
      part_no: partNo,
      stock_quantity: quantity,
      price: withGst,
      with_gst_price: withGst,
      without_gst_price: withoutGst,
      price_gst_percent: Number($("#admin-price-gst-percent").value) || 0,
      location_name: $("#admin-location").value.trim() || null,
    };
    try {
      const item = await request(id ? `/stock/${id}` : "/stock", {
        method: id ? "PUT" : "POST", body: JSON.stringify(payload),
      });
      const partFiles = $("#admin-part-images").files;
      const locationFiles = $("#admin-location-images").files;
      if (partFiles.length || locationFiles.length) {
        const form = new FormData();
        [...partFiles].forEach((file) => form.append("part_images", file));
        [...locationFiles].forEach((file) => form.append("location_images", file));
        await request(`/stock/${item.s_no}/images`, { method: "POST", body: form });
      }
      setMessage($("#stock-form-message"), id ? "Stock item updated." : "Stock item added.", "success");
      populateStockForm(null);
      await loadStock(state.page, state.query);
      toast("Inventory saved.");
    } catch (error) { setMessage($("#stock-form-message"), error.message, "error"); }
  }

  function renderBulkResult(result) {
    const feedback = $("#bulk-feedback");
    feedback.innerHTML = `<div class="bulk-result-summary">${result.success_count} succeeded · ${result.error_count} failed · ${result.processed} rows processed</div>${(result.results || []).map((row) => `<div class="bulk-row-result${row.status === "error" ? " error" : ""}"><span>Row ${row.row}</span><span>${escapeHtml(row.part_no || row.error || row.status)}</span><span>${escapeHtml(row.status)}</span></div>`).join("")}`;
  }

  async function submitWorkbook(event, endpoint) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const feedback = $("#bulk-feedback");
    feedback.textContent = "Processing workbook…";
    try {
      const result = await request(endpoint, { method: "POST", body: form });
      renderBulkResult(result);
      await loadStock(state.page, state.query);
      toast("Workbook processing finished.");
    } catch (error) {
      feedback.innerHTML = `<div class="bulk-result-summary">${escapeHtml(error.message)}</div>`;
    }
  }

  async function downloadTemplate() {
    try {
      const headers = { "X-Role": state.role };
      if (state.token) headers.Authorization = `Bearer ${state.token}`;
      const response = await fetch(`${API}/stock/excel-template`, { headers });
      if (!response.ok) {
        if (response.status === 401) expireSession();
        throw new Error("Could not download the template.");
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "stock-template.xlsx";
      link.click();
      URL.revokeObjectURL(url);
    } catch (error) { toast(error.message, true); }
  }

  function openDealerModal() {
    $("#dealer-form-message").textContent = "";
    $("#dealer-modal").showModal();
    $("#new-dealer-name").focus();
  }

  async function createDealer(event) {
    event.preventDefault();
    const payload = {
      name: $("#new-dealer-name").value.trim(),
      ph_no: $("#new-dealer-phone").value.trim() || null,
      address: $("#new-dealer-address").value.trim() || null,
    };
    try {
      const dealer = await request("/dealers", { method: "POST", body: JSON.stringify(payload) });
      await loadDealers();
      selectDealer(dealer);
      $("#dealer-modal").close();
      event.currentTarget.reset();
      toast(`${dealer.name} selected. You can start picking.`);
    } catch (error) { setMessage($("#dealer-form-message"), error.message, "error"); }
  }

  async function loadManagedDealers() {
    try {
      state.dealers = await request("/dealers");
      renderManagedDealers();
    } catch (error) { toast(error.message, true); }
  }

  function renderManagedDealers() {
    const term = $("#dealer-admin-search").value.trim().toLowerCase();
    const matches = state.dealers.filter((dealer) =>
      `${dealer.name} ${dealer.ph_no || ""} ${dealer.address || ""}`.toLowerCase().includes(term),
    );
    $("#managed-dealer-list").innerHTML = matches.length ? matches.map((dealer) => `
      <button class="managed-dealer-row" type="button" data-manage-dealer="${dealer.s_no}">
        <span class="dealer-avatar">${escapeHtml(dealer.name.slice(0, 1).toUpperCase())}</span>
        <span class="managed-dealer-copy"><strong>${escapeHtml(dealer.name)}</strong><small>${escapeHtml(dealer.ph_no || dealer.address || "No contact details")}</small></span>
        <span class="row-chevron">›</span>
      </button>`).join("") : `<div class="history-empty">No dealers match this search.</div>`;
  }

  function populateDealerForm(dealer) {
    $("#dealer-edit-id").value = dealer?.s_no ?? "";
    $("#dealer-edit-name").value = dealer?.name ?? "";
    $("#dealer-edit-phone").value = dealer?.ph_no ?? "";
    $("#dealer-edit-address").value = dealer?.address ?? "";
    $("#dealer-edit-title").textContent = dealer ? dealer.name : "Select a dealer";
    $("#dealer-delete").disabled = !dealer;
    setMessage($("#dealer-edit-message"), "");
  }

  async function saveDealerEdits(event) {
    event.preventDefault();
    const id = $("#dealer-edit-id").value;
    if (!id) {
      setMessage($("#dealer-edit-message"), "Choose a dealer from the list first.", "error");
      return;
    }
    try {
      const dealer = await request(`/dealers/${id}`, {
        method: "PUT",
        body: JSON.stringify({
          name: $("#dealer-edit-name").value.trim(),
          ph_no: $("#dealer-edit-phone").value.trim() || null,
          address: $("#dealer-edit-address").value.trim() || null,
        }),
      });
      await loadDealers();
      await loadManagedDealers();
      if (state.dealer?.s_no === dealer.s_no) selectDealer(dealer);
      populateDealerForm(dealer);
      setMessage($("#dealer-edit-message"), "Dealer details saved.", "success");
    } catch (error) { setMessage($("#dealer-edit-message"), error.message, "error"); }
  }

  async function deleteManagedDealer() {
    const id = $("#dealer-edit-id").value;
    if (!id || !window.confirm("Delete this dealer? Dealers with order history cannot be removed.")) return;
    try {
      await request(`/dealers/${id}`, { method: "DELETE" });
      if (state.dealer?.s_no === Number(id)) selectDealer(null);
      populateDealerForm(null);
      await loadDealers();
      await loadManagedDealers();
      toast("Dealer deleted.");
    } catch (error) { setMessage($("#dealer-edit-message"), error.message, "error"); }
  }

  async function clearOrderHistory() {
    if (!window.confirm("Permanently delete all completed and historical orders? Active queued orders will remain.")) return;
    try {
      const result = await request("/orders/history", { method: "DELETE" });
      await loadOrders();
      toast(`${result.deleted_orders} historical orders cleared.`);
    } catch (error) { toast(error.message, true); }
  }

  function bindEvents() {
    $$(".nav-tab").forEach((tab) => tab.addEventListener("click", () => showTab(tab.dataset.tab)));
    $("#role-switch").addEventListener("click", () => openAuthModal("login"));
    $("#auth-login-form").addEventListener("submit", signIn);
    $("#auth-setup-open").addEventListener("click", () => openPasswordSetup($("#auth-login-role").value, $("#auth-login-email").value.trim()));
    $("#auth-forgot-open").addEventListener("click", openPasswordReset);
    $("#auth-setup-form").addEventListener("submit", savePasswordWithOtp);
    $("#auth-send-otp").addEventListener("click", sendSetupOtp);
    $("#auth-back").addEventListener("click", () => showAuthView("login"));
    $$(".auth-close").forEach((button) => button.addEventListener("click", closeAuthModal));
    $("#auth-modal").addEventListener("cancel", (event) => {
      if (!state.token) event.preventDefault();
    });
    $("#auth-logout").addEventListener("click", signOut);
    $("#auth-setup-role").addEventListener("change", () => {
      $("#auth-setup-otp").value = "";
      setMessage($("#auth-setup-message"), "Request a new verification code for this account.");
    });
    $("#account-status-refresh").addEventListener("click", loadAccountStatus);
    $("#account-list").addEventListener("click", (event) => {
      const button = event.target.closest("[data-manage-account]");
      if (!button) return;
      const account = state.accounts.find((entry) => entry.role === button.dataset.manageAccount);
      openPasswordSetup(button.dataset.manageAccount, account?.email || "");
    });
    $("#dealer-picker").addEventListener("focus", () => renderDealerOptions($("#dealer-picker").value));
    $("#dealer-picker").addEventListener("input", (event) => renderDealerOptions(event.target.value));
    $("#dealer-options").addEventListener("click", (event) => {
      const button = event.target.closest("[data-dealer-id]");
      if (!button) return;
      const dealer = state.dealers.find((entry) => entry.s_no === Number(button.dataset.dealerId));
      if (dealer) selectDealer(dealer);
    });
    document.addEventListener("click", (event) => {
      if (!event.target.closest(".dealer-picker-wrap")) $("#dealer-options").hidden = true;
    });
    $("#add-dealer-open").addEventListener("click", openDealerModal);
    $("#dealer-modal-close").addEventListener("click", () => $("#dealer-modal").close());
    $("#dealer-modal-cancel").addEventListener("click", () => $("#dealer-modal").close());
    $("#dealer-form").addEventListener("submit", createDealer);

    $("#stock-search").addEventListener("input", (event) => {
      window.clearTimeout(suggestTimer);
      window.clearTimeout(window.stockSearchTimer);
      const value = event.target.value;
      suggestTimer = window.setTimeout(() => showStockSuggestions(value), 160);
      window.stockSearchTimer = window.setTimeout(() => loadStock(1, value.trim()), 520);
    });
    $("#stock-search").addEventListener("keydown", (event) => {
      if (event.key === "Enter") { event.preventDefault(); loadStock(1, event.currentTarget.value.trim()); $("#suggestions").hidden = true; }
      if (event.key === "Escape") $("#suggestions").hidden = true;
    });
    $("#suggestions").addEventListener("click", (event) => {
      const button = event.target.closest("[data-suggest-id]");
      if (!button) return;
      const selected = state.suggestions.find((item) => item.s_no === Number(button.dataset.suggestId));
      const q = selected?.part_name || button.querySelector("span")?.textContent || $("#stock-search").value;
      $("#stock-search").value = q;
      $("#suggestions").hidden = true;
      loadStock(1, q);
      if (selected) selectStock(selected);
    });
    $("#stock-grid").addEventListener("click", (event) => {
      const card = event.target.closest("[data-stock-id]");
      if (!card) return;
      const item = displayedStock().find((entry) => entry.s_no === Number(card.dataset.stockId));
      if (item) selectStock(item);
    });
    $("#pagination").addEventListener("click", (event) => {
      const button = event.target.closest("[data-page]");
      if (button && !button.disabled) loadStock(Number(button.dataset.page), state.query);
    });
    $("#photo-search-button").addEventListener("click", () => $("#photo-search-file").click());
    $("#camera-search-button").addEventListener("click", openCamera);
    $("#camera-close").addEventListener("click", closeCamera);
    $("#camera-modal").addEventListener("cancel", closeCamera);
    $("#camera-file-fallback").addEventListener("click", () => { closeCamera(); $("#photo-search-file").click(); });
    $("#camera-capture").addEventListener("click", captureAndSearch);
    $("#photo-search-file").addEventListener("change", (event) => {
      searchByPhoto(event.target.files?.[0]);
      event.target.value = "";
    });
    $("#inspector-content").addEventListener("click", (event) => {
      const tab = event.target.closest("[data-gallery]");
      if (tab) {
        state.galleryTab = tab.dataset.gallery;
        state.galleryIndex = 0;
        $("#inspector-content").innerHTML = renderInspector(state.selectedStock);
        return;
      }
      const thumb = event.target.closest("[data-gallery-index]");
      if (thumb) {
        state.galleryIndex = Number(thumb.dataset.galleryIndex);
        $("#inspector-content").innerHTML = renderInspector(state.selectedStock);
        return;
      }
      const step = event.target.closest("[data-quantity]");
      if (step) {
        const input = $("#pick-quantity");
        input.value = Math.max(1, Number(input.value) + Number(step.dataset.quantity));
        state.quantity = Number(input.value);
      }
      if (event.target.closest("#pick-item")) addSelectedToDraft();
      if (event.target.closest("#edit-selected-stock")) {
        showTab("stock-admin");
        populateStockForm(state.selectedStock);
      }
    });
    $("#inspector-content").addEventListener("input", (event) => {
      if (event.target.id === "pick-quantity") state.quantity = Math.max(1, Number(event.target.value) || 1);
    });
    $("#inspector-close").addEventListener("click", closeInspector);
    $("#inspector-scrim").addEventListener("click", closeInspector);
    const toggleQueue = () => {
      if (!$("#tab-picking").classList.contains("active")) {
        showTab("picking");
        if ($("#tab-picking").classList.contains("active")) openQueue();
        return;
      }
      if (queueIsOpen()) closeQueue();
      else openQueue();
    };
    $("#queue-open").addEventListener("click", toggleQueue);
    $("#queue-open-desktop").addEventListener("click", toggleQueue);
    $("#queue-close").addEventListener("click", closeQueue);
    $("#drawer-scrim").addEventListener("click", closeQueue);
    window.addEventListener("resize", syncQueueToggle);
    syncQueueToggle();
    $("#queue-list").addEventListener("click", (event) => {
      const print = event.target.closest("[data-print-order]");
      if (print) { printOrder(Number(print.dataset.printOrder)); return; }
      const complete = event.target.closest("[data-complete-order]");
      if (complete) { completeOrder(Number(complete.dataset.completeOrder)); return; }
      const cancel = event.target.closest("[data-cancel-order]");
      if (cancel) { cancelOrder(Number(cancel.dataset.cancelOrder)); return; }
      const card = event.target.closest("[data-queue-order]");
      if (card) {
        const id = Number(card.dataset.queueOrder);
        state.activeOrderId = state.activeOrderId === id ? null : id;
        renderQueue();
      }
    });
    $("#draft-items").addEventListener("click", (event) => {
      const remove = event.target.closest("[data-remove-draft]");
      if (!remove) return;
      state.draft.delete(Number(remove.dataset.removeDraft));
      renderDraft();
      if (state.selectedStock) $("#inspector-content").innerHTML = renderInspector(state.selectedStock);
      renderLiveMap();
    });
    $("#submit-pick").addEventListener("click", submitDraft);
    $("#draft-gst").addEventListener("input", updateDraftTotals);
    $("#draft-items").addEventListener("input", (event) => {
      const input = event.target.closest("[data-draft-price]");
      if (!input) return;
      const entry = state.draft.get(Number(input.dataset.draftPrice));
      if (entry) entry.price = Math.max(0, Number(input.value) || 0);
      updateDraftTotals();
    });
    $("#history-refresh").addEventListener("click", loadOrders);
    $("#clear-history").addEventListener("click", clearOrderHistory);

    $("#stock-form").addEventListener("submit", saveStock);
    $("#admin-price-without-gst").addEventListener("input", updateStockGstPercent);
    $("#admin-price-with-gst").addEventListener("input", updateStockGstPercent);
    $("#stock-form-reset").addEventListener("click", () => populateStockForm(null));
    $("#admin-stock-search").addEventListener("input", () => {
      window.clearTimeout(adminSearchTimer);
      adminSearchTimer = window.setTimeout(() => loadAdminStockResults(), 220);
    });
    $("#admin-stock-results").addEventListener("click", (event) => {
      const deleteButton = event.target.closest("[data-admin-delete]");
      if (deleteButton) { deleteStockItem(deleteButton.dataset.adminDelete); return; }
      const editButton = event.target.closest("[data-admin-edit]");
      if (editButton) editStockById(editButton.dataset.adminEdit);
    });
    $("#download-template").addEventListener("click", downloadTemplate);
    $("#bulk-upload-form").addEventListener("submit", (event) => submitWorkbook(event, "/stock/bulk-upload"));
    $("#bulk-delete-form").addEventListener("submit", (event) => submitWorkbook(event, "/stock/bulk-delete"));

    $("#dealer-list-refresh").addEventListener("click", loadManagedDealers);
    $("#dealer-admin-search").addEventListener("input", renderManagedDealers);
    $("#managed-dealer-list").addEventListener("click", (event) => {
      const row = event.target.closest("[data-manage-dealer]");
      if (row) populateDealerForm(state.dealers.find((dealer) => dealer.s_no === Number(row.dataset.manageDealer)));
    });
    $("#dealer-edit-form").addEventListener("submit", saveDealerEdits);
    $("#dealer-edit-clear").addEventListener("click", () => populateDealerForm(null));
    $("#dealer-delete").addEventListener("click", deleteManagedDealer);

    $("#zone-add").addEventListener("click", () => populateZoneForm(null));
    $("#zone-form").addEventListener("submit", saveZone);
    $("#zone-delete").addEventListener("click", deleteZone);
    $("#editor-floor-map").addEventListener("click", (event) => {
      const zone = event.target.closest("[data-zone-id]");
      if (zone) populateZoneForm(state.zones.find((item) => item.zone_id === Number(zone.dataset.zoneId)));
    });
    $("#zone-list").addEventListener("click", (event) => {
      const button = event.target.closest("[data-zone-list-id]");
      if (button) populateZoneForm(state.zones.find((item) => item.zone_id === Number(button.dataset.zoneListId)));
    });
    ["#zone-code", "#zone-label", "#zone-region", "#zone-x", "#zone-y", "#zone-w", "#zone-h", "#zone-color"].forEach((selector) => {
      $(selector).addEventListener("input", previewZoneForm);
      $(selector).addEventListener("change", previewZoneForm);
    });
  }

  function queueIsMobile() { return window.matchMedia("(max-width: 768px)").matches; }
  function queueIsOpen() {
    return queueIsMobile()
      ? $("#queue-sidebar").classList.contains("open")
      : !$(".workspace").classList.contains("queue-collapsed");
  }
  function syncQueueToggle() {
    const isOpen = queueIsOpen();
    $("#queue-open").setAttribute("aria-expanded", String(isOpen));
    $("#queue-open-desktop").setAttribute("aria-expanded", String(isOpen));
    $("#queue-toggle-label").textContent = queueIsMobile()
      ? "Picking queue"
      : `${isOpen ? "Hide" : "Show"} picking queue`;
    $("#queue-toggle-label-desktop").textContent = `${isOpen ? "Hide" : "Show"} picking queue`;
  }
  function openQueue() {
    if (queueIsMobile()) {
      $("#queue-sidebar").classList.add("open");
      $("#drawer-scrim").classList.add("visible");
    } else {
      $(".workspace").classList.remove("queue-collapsed");
    }
    syncQueueToggle();
  }
  function closeQueue() {
    if (queueIsMobile()) {
      $("#queue-sidebar").classList.remove("open");
      $("#drawer-scrim").classList.remove("visible");
    } else {
      $(".workspace").classList.add("queue-collapsed");
    }
    syncQueueToggle();
  }
  function closeInspector() {
    $("#inspector").classList.remove("open");
    $("#inspector-scrim").classList.remove("visible");
  }

  async function init() {
    bindEvents();
    setRole(state.role);
    renderDraft();
    try {
      const status = await loadAccountStatus();
      if (status?.current && state.token) {
        setSession({ access_token: state.token, role: status.current.role, email: status.current.email });
        await loadSignedInData();
      } else {
        clearLocalSession();
        openAuthModal("login");
      }
    } catch (error) {
      toast(error.message, true);
      openAuthModal("login");
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();
