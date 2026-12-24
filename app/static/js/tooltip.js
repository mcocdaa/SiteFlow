(function () {
  "use strict";

  var SUPPORTS_POPOVER =
    typeof HTMLElement !== "undefined" &&
    Object.prototype.hasOwnProperty.call(HTMLElement.prototype, "popover");

  if (document.documentElement) {
    document.documentElement.classList.add("sf-popover-tips");
  }

  function isPopoverOpen(el) {
    if (!el) return false;
    if (!SUPPORTS_POPOVER) return el.classList.contains("is-open");
    try {
      return el.matches(":popover-open");
    } catch (e) {
      return false;
    }
  }

  function openPopoverTop(el, forcePromote) {
    if (!el) return;
    if (!SUPPORTS_POPOVER) {
      el.classList.add("is-open");
      return;
    }
    var already = isPopoverOpen(el);
    if (already && forcePromote) {
      try {
        el.hidePopover();
      } catch (e) {}
      already = false;
    }
    if (!already) {
      try {
        el.showPopover();
      } catch (e) {}
    }
  }

  function closePopover(el) {
    if (!el) return;
    if (!SUPPORTS_POPOVER) {
      el.classList.remove("is-open");
      return;
    }
    if (isPopoverOpen(el)) {
      try {
        el.hidePopover();
      } catch (e) {}
    }
  }

  var TRIGGER_SELECTOR = "[data-hover-tip], [data-tip]";
  var tooltipEl = null;
  var activeTrigger = null;
  var showTimer = null;
  var hideTimer = null;
  var triggerHadOwnDescribedBy = false;

  function ensureTooltipEl() {
    if (tooltipEl && document.body && document.body.contains(tooltipEl)) {
      return tooltipEl;
    }
    if (!document.body) return null;
    tooltipEl = document.createElement("div");
    tooltipEl.id = "sf-hover-tooltip";
    tooltipEl.className = "sf-hover-tooltip" + (SUPPORTS_POPOVER ? "" : " sf-popover-fallback");
    tooltipEl.setAttribute("role", "tooltip");
    if (SUPPORTS_POPOVER) {
      tooltipEl.setAttribute("popover", "manual");
    }
    tooltipEl.addEventListener("mouseenter", function () {
      clearTimeout(hideTimer);
    });
    tooltipEl.addEventListener("mouseleave", function () {
      scheduleTooltipHide(110);
    });
    document.body.appendChild(tooltipEl);
    return tooltipEl;
  }

  function resolveTriggerTip(trigger) {
    if (!trigger) return "";
    var hoverKey = trigger.getAttribute("data-i18n-hover-tip");
    if (hoverKey && window.SiteFlowI18n && window.SiteFlowI18n.t) {
      var vars = null;
      var rawVars = trigger.getAttribute("data-i18n-hover-tip-vars");
      if (rawVars) {
        try {
          vars = JSON.parse(rawVars);
        } catch (e) {
          vars = null;
        }
      }
      var translated = window.SiteFlowI18n.t(hoverKey, vars);
      if (translated && translated !== hoverKey) {
        trigger.setAttribute("data-hover-tip", translated);
        return translated;
      }
    }
    var hoverText = (trigger.getAttribute("data-hover-tip") || "").trim();
    if (hoverText) return hoverText;

    var tipKey = trigger.getAttribute("data-i18n-tip");
    if (tipKey && window.SiteFlowI18n && window.SiteFlowI18n.t) {
      var translatedTip = window.SiteFlowI18n.t(tipKey);
      if (translatedTip && translatedTip !== tipKey) {
        trigger.setAttribute("data-tip", translatedTip);
        return translatedTip;
      }
    }
    return (trigger.getAttribute("data-tip") || "").trim();
  }

  function clearTriggerAria() {
    if (activeTrigger && !triggerHadOwnDescribedBy) {
      activeTrigger.removeAttribute("aria-describedby");
    }
    triggerHadOwnDescribedBy = false;
  }

  function hideTooltipImmediate() {
    clearTimeout(showTimer);
    clearTimeout(hideTimer);
    clearTriggerAria();
    activeTrigger = null;
    if (tooltipEl) {
      closePopover(tooltipEl);
    }
  }

  function scheduleTooltipHide(delay) {
    clearTimeout(showTimer);
    clearTimeout(hideTimer);
    hideTimer = setTimeout(function () {
      hideTooltipImmediate();
    }, typeof delay === "number" ? delay : 110);
  }

  function positionTooltip(trigger) {
    var tip = ensureTooltipEl();
    if (!tip || !trigger || !document.contains(trigger)) {
      hideTooltipImmediate();
      return;
    }
    var text = resolveTriggerTip(trigger);
    if (!text) {
      hideTooltipImmediate();
      return;
    }

    tip.textContent = text;
    tip.style.left = "-9999px";
    tip.style.top = "-9999px";
    openPopoverTop(tip, Boolean(document.querySelector("dialog[open]")));

    var triggerRect = trigger.getBoundingClientRect();
    var tipRect = tip.getBoundingClientRect();
    if (triggerRect.width === 0 && triggerRect.height === 0) {
      hideTooltipImmediate();
      return;
    }

    var gap = 8;
    var pad = 10;
    var vw = window.innerWidth;
    var vh = window.innerHeight;

    var preferBottom =
      trigger.getAttribute("data-hover-placement") === "bottom" ||
      Boolean(
        trigger.closest(
          ".site-header, .preview-header, .palette-header, .floating-top-actions, .blog-actions, .resume-actions, .bottle-actions"
        )
      );
    var placement = preferBottom ? "bottom" : "top";
    var top = preferBottom
      ? triggerRect.bottom + gap
      : triggerRect.top - tipRect.height - gap;
    if (preferBottom && top + tipRect.height > vh - pad && triggerRect.top - tipRect.height - gap >= pad) {
      placement = "top";
      top = triggerRect.top - tipRect.height - gap;
    } else if (!preferBottom && top < pad) {
      var below = triggerRect.bottom + gap;
      if (below + tipRect.height <= vh - pad || vh - triggerRect.bottom >= triggerRect.top) {
        placement = "bottom";
        top = below;
      }
    }
    top = Math.max(pad, Math.min(top, Math.max(pad, vh - tipRect.height - pad)));

    var triggerCenterX = triggerRect.left + triggerRect.width / 2;
    var left = triggerCenterX - tipRect.width / 2;
    left = Math.max(pad, Math.min(left, Math.max(pad, vw - tipRect.width - pad)));

    var arrowX = Math.max(14, Math.min(tipRect.width - 14, triggerCenterX - left));

    tip.setAttribute("data-placement", placement);
    tip.style.left = Math.round(left) + "px";
    tip.style.top = Math.round(top) + "px";
    tip.style.setProperty("--sf-tip-arrow-x", Math.round(arrowX) + "px");
  }

  function showTooltipFor(trigger, immediate) {
    if (!trigger) return;
    clearTimeout(hideTimer);
    clearTimeout(showTimer);
    var alreadyVisible = tooltipEl && isPopoverOpen(tooltipEl);
    var delay = immediate || alreadyVisible ? 0 : 70;

    function activate() {
      if (!document.contains(trigger)) return;
      if (activeTrigger !== trigger) {
        clearTriggerAria();
        activeTrigger = trigger;
        triggerHadOwnDescribedBy = trigger.hasAttribute("aria-describedby");
        if (!triggerHadOwnDescribedBy) {
          trigger.setAttribute("aria-describedby", "sf-hover-tooltip");
        }
      }
      positionTooltip(trigger);
    }

    if (delay === 0) {
      activate();
    } else {
      showTimer = setTimeout(activate, delay);
    }
  }

  document.addEventListener("mouseover", function (event) {
    var target = event.target;
    if (!target || !target.closest) return;
    if (tooltipEl && tooltipEl.contains(target)) {
      clearTimeout(hideTimer);
      return;
    }
    var trigger = target.closest(TRIGGER_SELECTOR);
    if (!trigger) return;
    if (trigger === activeTrigger && tooltipEl && isPopoverOpen(tooltipEl)) {
      clearTimeout(hideTimer);
      return;
    }
    showTooltipFor(trigger, false);
  });

  document.addEventListener("mouseout", function (event) {
    var target = event.target;
    if (!target || !target.closest) return;
    var trigger = target.closest(TRIGGER_SELECTOR);
    if (!trigger) return;
    var related = event.relatedTarget;
    if (related && (trigger.contains(related) || (tooltipEl && tooltipEl.contains(related)))) {
      return;
    }
    if (trigger === activeTrigger) {
      scheduleTooltipHide(120);
    } else {
      clearTimeout(showTimer);
    }
  });

  document.addEventListener("focusin", function (event) {
    var target = event.target;
    if (!target || !target.closest) return;
    var trigger = target.closest(TRIGGER_SELECTOR);
    if (!trigger) return;
    showTooltipFor(trigger, true);
  });

  document.addEventListener("focusout", function (event) {
    var target = event.target;
    if (!target || !target.closest) return;
    var trigger = target.closest(TRIGGER_SELECTOR);
    if (!trigger) return;
    if (trigger === activeTrigger) {
      if (trigger.matches && trigger.matches(":hover")) return;
      scheduleTooltipHide(60);
    }
  });

  document.addEventListener(
    "keydown",
    function (event) {
      if (event.key === "Escape" && tooltipEl && isPopoverOpen(tooltipEl)) {
        event.preventDefault();
        event.stopImmediatePropagation();
        hideTooltipImmediate();
      }
    },
    true
  );

  window.addEventListener(
    "scroll",
    function () {
      if (tooltipEl && isPopoverOpen(tooltipEl)) {
        hideTooltipImmediate();
      }
    },
    true
  );
  window.addEventListener("resize", function () {
    if (activeTrigger && tooltipEl && isPopoverOpen(tooltipEl)) {
      clearTimeout(hideTimer);
      positionTooltip(activeTrigger);
    }
  });

  window.addEventListener("siteflow:langchange", function () {
    if (activeTrigger && tooltipEl && isPopoverOpen(tooltipEl)) {
      clearTimeout(hideTimer);
      positionTooltip(activeTrigger);
    }
  });

  window.SiteFlowTooltip = {
    hide: hideTooltipImmediate,
    show: showTooltipFor,
    refresh: function () {
      if (activeTrigger && tooltipEl && isPopoverOpen(tooltipEl)) {
        positionTooltip(activeTrigger);
      }
    }
  };
})();
