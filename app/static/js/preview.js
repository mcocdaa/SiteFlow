(function () {
  "use strict";

  var modal = document.getElementById("preview-modal");
  if (!modal) return;

  var frame = document.getElementById("preview-frame");
  var box = document.getElementById("preview-box");
  var loader = document.getElementById("preview-loader");
  var titleEl = document.getElementById("preview-title");
  var badgeEl = document.getElementById("preview-badge");
  var openLink = document.getElementById("preview-open-link");
  var rotateBtn = document.getElementById("preview-rotate");
  var qrToggle = document.getElementById("preview-qr-toggle");
  var qrPopover = document.getElementById("qr-popover");
  var qrBackdrop = document.getElementById("qr-backdrop");
  var qrImgWrap = document.getElementById("qr-img-wrap");
  var qrUrlText = document.getElementById("qr-url-text");
  var qrClose = document.getElementById("qr-close");
  var viewportBtns = modal.querySelectorAll(".preview-vbtn[data-vp]");

  var currentSlug = "";
  var currentVp = "100%";
  var isRotated = false;

  function t(key, fallback) {
    if (window.SiteFlowI18n && window.SiteFlowI18n.t) {
      return window.SiteFlowI18n.t(key);
    }
    return fallback || key;
  }

  function translateText(str) {
    if (window.SiteFlowI18n && window.SiteFlowI18n.translateText) {
      return window.SiteFlowI18n.translateText(str);
    }
    return str;
  }

  function closeQr() {
    if (qrPopover) qrPopover.hidden = true;
    if (qrBackdrop) qrBackdrop.hidden = true;
    if (qrToggle) qrToggle.classList.remove("is-open");
  }

  function setViewport(vp) {
    closeQr();
    currentVp = vp;
    isRotated = false;
    viewportBtns.forEach(function (btn) {
      btn.classList.toggle("active", btn.getAttribute("data-vp") === vp);
    });

    if (vp === "100%") {
      box.style.width = "100%";
      box.style.height = "100%";
      rotateBtn.hidden = true;
    } else if (vp === "768px") {
      box.style.width = "768px";
      box.style.height = "100%";
      rotateBtn.hidden = false;
    } else if (vp === "375px") {
      box.style.width = "375px";
      box.style.height = "100%";
      rotateBtn.hidden = false;
    }
  }

  function toggleRotate() {
    closeQr();
    isRotated = !isRotated;
    if (currentVp === "768px") {
      box.style.width = isRotated ? "1024px" : "768px";
    } else if (currentVp === "375px") {
      box.style.width = isRotated ? "667px" : "375px";
    }
  }

  function getCurrentLang() {
    if (window.SiteFlowI18n && window.SiteFlowI18n.getLang) {
      return window.SiteFlowI18n.getLang();
    }
    return document.documentElement.getAttribute("data-lang") || "zh";
  }

  function syncFrameLang(langOverride) {
    if (!frame || !frame.contentWindow) return;
    var lang = langOverride || getCurrentLang();
    try {
      frame.contentWindow.postMessage({ type: "siteflow:lang", lang: lang }, "*");
    } catch (e) {}
  }

  function openPreview(slug, title, type, triggerEl) {
    currentSlug = slug;
    var origZhTitle = "";
    if (triggerEl && triggerEl.getAttribute) {
      origZhTitle = triggerEl.getAttribute("data-zh-title-orig") || triggerEl.getAttribute("data-title") || "";
    }
    var rawTitle = origZhTitle || title || slug;
    if (window.SiteFlowI18n && window.SiteFlowI18n.toZhText) {
      rawTitle = window.SiteFlowI18n.toZhText(rawTitle);
    }
    titleEl.removeAttribute("data-i18n");
    titleEl.setAttribute("data-i18n-auto", "");
    titleEl.setAttribute("data-zh-orig", rawTitle);
    titleEl.textContent = translateText(rawTitle);
    badgeEl.textContent = (type || "HTML").toUpperCase();
    var projectUrl = "/projects/" + slug + "/";
    var langParam = getCurrentLang() === "en" ? "en" : "zh-CN";
    var frameUrl = projectUrl + "?lang=" + encodeURIComponent(langParam);
    openLink.href = projectUrl;
    openLink.target = "_blank";

    setViewport("100%");
    closeQr();
    loader.hidden = false;

    frame.onload = function () {
      loader.hidden = true;
      syncFrameLang();
    };
    frame.src = frameUrl;

    if (window.SiteFlowTooltip && window.SiteFlowTooltip.hide) {
      window.SiteFlowTooltip.hide();
    }
    if (!modal.open) {
      if (typeof modal.showModal === "function") {
        modal.showModal();
      } else {
        modal.setAttribute("open", "");
      }
    }
  }

  function resetPreviewState() {
    if (window.SiteFlowTooltip && window.SiteFlowTooltip.hide) {
      window.SiteFlowTooltip.hide();
    }
    frame.src = "about:blank";
    closeQr();
    modal.returnValue = "";
  }

  function closePreview() {
    if (modal.open) {
      if (typeof modal.close === "function") {
        modal.close();
      } else {
        modal.removeAttribute("open");
        resetPreviewState();
      }
    } else {
      resetPreviewState();
    }
  }

  function loadQr() {
    if (!qrPopover.hidden) {
      closeQr();
      return;
    }
    qrPopover.hidden = false;
    if (qrBackdrop) qrBackdrop.hidden = false;
    if (qrToggle) {
      qrToggle.classList.add("is-open");
      if (qrToggle.blur) qrToggle.blur();
    }

    var fullUrl = location.origin + "/projects/" + currentSlug + "/";
    qrUrlText.textContent = fullUrl;
    qrImgWrap.innerHTML = '<div class="qr-loading">' + t("preview.qr_loading", "生成二维码中...") + '</div>';

    fetch("/api/qrcode?url=" + encodeURIComponent(fullUrl))
      .then(function (res) {
        if (!res.ok) throw new Error(t("preview.qr_error", "二维码生成失败"));
        return res.text();
      })
      .then(function (svgHtml) {
        qrImgWrap.innerHTML = svgHtml;
      })
      .catch(function (err) {
        qrImgWrap.innerHTML = '<div class="qr-error">' + (err.message || t("preview.qr_load_error", "无法加载")) + '</div>';
      });
  }

  // Viewport buttons
  viewportBtns.forEach(function (btn) {
    btn.addEventListener("click", function () {
      setViewport(btn.getAttribute("data-vp"));
    });
  });

  if (rotateBtn) rotateBtn.addEventListener("click", toggleRotate);
  if (qrToggle) qrToggle.addEventListener("click", loadQr);
  if (qrClose) qrClose.addEventListener("click", closeQr);
  if (qrBackdrop) qrBackdrop.addEventListener("click", closeQr);

  // Close handlers
  modal.addEventListener("close", resetPreviewState);

  modal.addEventListener("cancel", function (e) {
    if (qrPopover && !qrPopover.hidden) {
      e.preventDefault();
      closeQr();
    }
  });

  modal.addEventListener("click", function (e) {
    if (e.target === modal || e.target.closest('[data-action="close-preview"]')) {
      closePreview();
    }
  });

  document.addEventListener("click", function (e) {
    if (!qrPopover.hidden && !qrPopover.contains(e.target) && !qrToggle.contains(e.target)) {
      closeQr();
    }
  });

  window.addEventListener("siteflow:langchange", function (e) {
    if (modal.open) {
      var nextLang = (e && e.detail && e.detail.lang) ? e.detail.lang : getCurrentLang();
      var origZh = titleEl.getAttribute("data-zh-orig") || "";
      if (origZh) {
        titleEl.textContent = translateText(origZh);
      }
      syncFrameLang(nextLang);
    }
  });

  // Global listener for preview buttons
  document.addEventListener("click", function (e) {
    var trigger = e.target.closest('[data-action="quick-preview"], [data-action="preview"]');
    if (!trigger) return;
    e.preventDefault();
    e.stopPropagation();

    var slug = trigger.getAttribute("data-slug");
    var title = trigger.getAttribute("data-zh-title-orig") || trigger.getAttribute("data-title");
    var type = trigger.getAttribute("data-type") || "html";
    var sourceEl = trigger;
    if (!slug) {
      var row = trigger.closest("[data-id], .card");
      if (row) {
        slug = row.getAttribute("data-slug");
        title = row.getAttribute("data-zh-title-orig") || row.getAttribute("data-title") || title;
        type = row.getAttribute("data-type") || type;
        sourceEl = row;
      }
    }
    if (slug) {
      openPreview(slug, title, type, sourceEl);
    }
  });

  window.SiteFlowPreview = { open: openPreview, close: closePreview };
})();
