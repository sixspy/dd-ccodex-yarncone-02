(function () {
  const base = "";

  async function request(path, options) {
    const res = await fetch(base + path, {
      credentials: "include",
      headers: { "Content-Type": "application/json", ...(options && options.headers) },
      ...options,
    });
    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch (e) {
      data = { raw: text };
    }
    if (!res.ok) {
      const msg = (data && data.detail) || res.statusText || "请求失败";
      const err = new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
      err.status = res.status;
      // 登录过期/未登录：硬清会话，退回登录页，禁止借班长口令在过期会话里盖章。
      if (res.status === 401) {
        err.message = "请先登录";
        try {
          window.dispatchEvent(new CustomEvent("yarncone:unauthorized"));
        } catch (e) {
          /* 测试环境无 CustomEvent 时忽略 */
        }
      }
      throw err;
    }
    return data;
  }

  window.YarnApi = {
    login(username, password) {
      return request("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ username, password }),
      });
    },
    logout() {
      return request("/api/auth/logout", { method: "POST" });
    },
    me() {
      return request("/api/auth/me");
    },
    listCones(q) {
      const qs = new URLSearchParams(q || {}).toString();
      return request("/api/cones" + (qs ? "?" + qs : ""));
    },
    getCone(id) {
      return request("/api/cones/" + id);
    },
    getTimeline(id) {
      return request("/api/cones/" + id + "/timeline");
    },
    listVats() {
      return request("/api/vats");
    },
    startVat(vat, lotId) {
      return request("/api/vats/" + encodeURIComponent(vat) + "/start", {
        method: "POST",
        body: JSON.stringify({ lot_id: lotId }),
      });
    },
    closeVat(vat, lotId) {
      return request("/api/vats/" + encodeURIComponent(vat) + "/close", {
        method: "POST",
        body: JSON.stringify({ lot_id: lotId }),
      });
    },
    signOutbound(lotId) {
      return request("/api/outbound/sign", {
        method: "POST",
        body: JSON.stringify({ lot_id: lotId }),
      });
    },
    outboundGate(lotId) {
      return request("/api/outbound/gate/" + lotId);
    },
    returnColorfast(lotId, stripLotCode, returnedBy) {
      return request("/api/cones/" + lotId + "/colorfast-return", {
        method: "POST",
        body: JSON.stringify({ strip_lot_code: stripLotCode, returned_by: returnedBy }),
      });
    },
    listSlips() {
      return request("/api/outbound/slips");
    },
    shiftBoard() {
      return request("/api/shift-board");
    },
    pendingCuts() {
      return request("/api/pending-cuts");
    },
    postMeters(id, upper, lower) {
      return request("/api/cones/" + id + "/meters", {
        method: "POST",
        body: JSON.stringify({
          upper_meters: upper,
          lower_meters: lower,
          bobbin_aligned: true,
        }),
      });
    },
  };
})();