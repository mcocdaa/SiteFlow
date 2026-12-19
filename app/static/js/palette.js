(function () {
  "use strict";

  var overlay = document.getElementById("cmd-palette");
  if (!overlay) return;

  var input = document.getElementById("palette-input");
  var resultsBox = document.getElementById("palette-results");
  var closeBtn = document.getElementById("palette-close");

  var activeIndex = 0;
  var items = [];
  var debounceTimer = null;
  var requestController = null;
  var requestVersion = 0;
  var returnFocus = null;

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

  function getSystemCommands() {
    return [
      {
        id: "cmd-theme",
        title: t("palette.cmd_theme_title", "切换深浅色"),
        description: t("palette.cmd_theme_desc", "在深色与浅色外观之间切换"),
        type: "action",
        action: function () {
          var isDark = document.documentElement.getAttribute("data-theme") === "dark" ||
            (!document.documentElement.getAttribute("data-theme") && window.matchMedia("(prefers-color-scheme: dark)").matches);
          var nextTheme = isDark ? "light" : "dark";
          document.documentElement.setAttribute("data-theme", nextTheme);
          try {
            localStorage.setItem("sf_theme", nextTheme);
          } catch (e) {}
        }
      },
      {
        id: "cmd-lang",
        title: t("palette.cmd_lang_title", "切换界面语言"),
        description: t("palette.cmd_lang_desc", "在中文与英文界面之间即时切换"),
        type: "action",
        action: function () {
          if (window.SiteFlowI18n && window.SiteFlowI18n.toggleLang) {
            window.SiteFlowI18n.toggleLang();
          }
        }
      },
      {
        id: "cmd-gallery",
        title: t("palette.cmd_gallery_title", "返回首页"),
        description: t("palette.cmd_gallery_desc", "浏览聚合展示的所有作品与空间"),
        type: "nav",
        url: "/"
      },
      {
        id: "cmd-admin",
        title: t("palette.cmd_admin_title", "进入管理后台"),
        description: t("palette.cmd_admin_desc", "管理作品与查看访问统计"),
        type: "nav",
        url: "/admin"
      }
    ];
  }

  try {
    var savedTheme = localStorage.getItem("sf_theme");
    if (savedTheme) {
      document.documentElement.setAttribute("data-theme", savedTheme);
    }
  } catch (e) {}

  function openPalette(trigger) {
    if (window.SiteFlowTooltip && window.SiteFlowTooltip.hide) {
      window.SiteFlowTooltip.hide();
    }
    returnFocus = trigger || document.activeElement;
    if (!overlay.open) {
      overlay.showModal();
    }
    input.value = "";
    activeIndex = 0;
    fetchResults("");
    input.focus();
  }

  function closePalette() {
    if (!overlay.open) return;
    requestVersion += 1;
    if (requestController) {
      requestController.abort();
      requestController = null;
    }
    overlay.close();
  }

  overlay.addEventListener("close", function () {
    input.value = "";
    input.removeAttribute("aria-activedescendant");
    if (returnFocus && document.contains(returnFocus)) {
      returnFocus.focus();
    }
    returnFocus = null;
  });

  overlay.addEventListener("cancel", function (event) {
    event.preventDefault();
    closePalette();
  });

  function updateActiveOption() {
    var activeEl = null;
    resultsBox.querySelectorAll(".palette-item").forEach(function (el) {
      var selected = Number(el.getAttribute("data-index")) === activeIndex;
      el.classList.toggle("active", selected);
      el.setAttribute("aria-selected", selected ? "true" : "false");
      if (selected) activeEl = el;
    });
    if (activeEl) {
      input.setAttribute("aria-activedescendant", activeEl.id);
    } else {
      input.removeAttribute("aria-activedescendant");
    }
  }

  function renderList() {
    resultsBox.innerHTML = "";
    if (items.length === 0) {
      resultsBox.innerHTML = '<div class="palette-empty">' + escapeHtml(t("palette.empty", "没有找到相关内容")) + '</div>';
      input.removeAttribute("aria-activedescendant");
      return;
    }

    var hasCommands = items.some(function (item) { return item.type === "action" || item.type === "nav"; });
    var hasProjects = items.some(function (item) { return item.type !== "action" && item.type !== "nav"; });
    var showGroups = hasCommands && hasProjects;
    var currentGroup = "";

    items.forEach(function (item, idx) {
      if (showGroups) {
        var groupName = item.type === "action" || item.type === "nav"
          ? t("palette.group_actions", "命令")
          : t("palette.group_projects", "作品与空间");
        if (groupName !== currentGroup) {
          currentGroup = groupName;
          var groupEl = document.createElement("div");
          groupEl.className = "palette-group-title";
          groupEl.textContent = currentGroup;
          resultsBox.appendChild(groupEl);
        }
      }

      var el = document.createElement("div");
      el.className = "palette-item";
      el.id = "palette-option-" + idx;
      el.setAttribute("role", "option");
      el.setAttribute("data-index", idx);

      var dispTitle = translateText(item.title);
      var dispSpace = item.space ? translateText(item.space) : "";
      var isCommand = item.type === "action" || item.type === "nav";
      var dispDesc = !isCommand && item.description ? translateText(item.description) : "";

      var metaHtml = "";
      if (dispSpace) {
        metaHtml += '<span class="palette-space-tag">' + escapeHtml(dispSpace) + '</span>';
      }
      if (dispDesc) {
        metaHtml += '<span class="palette-item-desc">' + escapeHtml(dispDesc) + '</span>';
      }

      el.innerHTML =
        '<div class="palette-item-main">' +
          '<div class="palette-item-title"><span>' + escapeHtml(dispTitle) + '</span></div>' +
          (metaHtml ? '<div class="palette-item-meta">' + metaHtml + '</div>' : '') +
        '</div>';

      el.addEventListener("click", function () {
        selectItem(idx);
      });
      el.addEventListener("mousemove", function () {
        if (activeIndex !== idx) {
          activeIndex = idx;
          updateActiveOption();
        }
      });

      resultsBox.appendChild(el);
    });

    updateActiveOption();
    scrollActiveIntoView();
  }

  function scrollActiveIntoView() {
    var activeEl = resultsBox.querySelector(".palette-item.active");
    if (activeEl) {
      activeEl.scrollIntoView({ block: "nearest" });
    }
  }

  function escapeHtml(str) {
    if (!str) return "";
    return str.replace(/[&<>"']/g, function (m) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[m];
    });
  }

  function matchesProjectQuery(p, q) {
    if (!q) return true;
    var dispTitle = translateText(p.title || "");
    var dispDesc = translateText(p.description || "");
    var dispSpace = translateText(p.space || "");
    var haystack = [
      p.title || "",
      dispTitle,
      p.slug || "",
      p.description || "",
      dispDesc,
      p.type || "",
      p.space || "",
      dispSpace
    ].join(" ").toLowerCase();
    return haystack.indexOf(q) !== -1;
  }

  function fetchResults(query) {
    var q = query.trim().toLowerCase();
    var version = ++requestVersion;
    if (requestController) requestController.abort();
    var controller = new AbortController();
    requestController = controller;

    var sysCmds = q ? getSystemCommands() : [];
    var filteredCmds = sysCmds.filter(function (cmd) {
      return cmd.title.toLowerCase().indexOf(q) !== -1 || cmd.description.toLowerCase().indexOf(q) !== -1;
    });

    function isCurrent() {
      return version === requestVersion && overlay.open;
    }

    fetch("/api/search?q=" + encodeURIComponent(q), { signal: controller.signal })
      .then(function (res) {
        if (!res.ok) return [];
        return res.json();
      })
      .then(function (projects) {
        if (!isCurrent()) return [];
        if (q && projects.length === 0) {
          return fetch("/api/search?q=", { signal: controller.signal })
            .then(function (r) { return r.ok ? r.json() : []; })
            .then(function (allProjects) {
              return allProjects.filter(function (p) { return matchesProjectQuery(p, q); });
            });
        }
        return projects;
      })
      .then(function (projects) {
        if (!isCurrent()) return;
        items = filteredCmds.concat(projects);
        activeIndex = 0;
        renderList();
      })
      .catch(function (error) {
        if (!isCurrent() || error.name === "AbortError") return;
        items = filteredCmds;
        activeIndex = 0;
        renderList();
      });
  }

  function selectItem(idx) {
    var item = items[idx];
    if (!item) return;
    closePalette();

    if (item.action) {
      item.action();
    } else if (item.url) {
      location.href = item.url;
    }
  }

  window.addEventListener("siteflow:langchange", function () {
    if (overlay.open) {
      fetchResults(input.value);
    }
  });

  input.addEventListener("keydown", function (e) {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (items.length > 0) {
        activeIndex = (activeIndex + 1) % items.length;
        updateActiveOption();
        scrollActiveIntoView();
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (items.length > 0) {
        activeIndex = (activeIndex - 1 + items.length) % items.length;
        updateActiveOption();
        scrollActiveIntoView();
      }
    } else if (e.key === "Enter") {
      e.preventDefault();
      selectItem(activeIndex);
    }
  });

  input.addEventListener("input", function () {
    clearTimeout(debounceTimer);
    debounceTimer = setTimeout(function () {
      fetchResults(input.value);
    }, 120);
  });

  document.addEventListener("keydown", function (e) {
    if (e.isComposing || e.keyCode === 229) return;
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (!overlay.open) {
        openPalette();
      } else {
        closePalette();
      }
      return;
    }

    if (e.key === "/" && !overlay.open) {
      var activeElement = document.activeElement;
      var tag = (activeElement && activeElement.tagName) || "";
      if (["INPUT", "TEXTAREA", "SELECT"].indexOf(tag) === -1 && !activeElement.isContentEditable) {
        e.preventDefault();
        openPalette();
      }
    }
  });

  document.addEventListener("click", function (e) {
    var trigger = e.target.closest('[data-action="open-palette"], #cmd-k-trigger');
    if (trigger) {
      e.preventDefault();
      openPalette(trigger);
    }
  });

  if (closeBtn) closeBtn.addEventListener("click", closePalette);
  overlay.addEventListener("click", function (e) {
    if (e.target === overlay) closePalette();
  });

  window.SiteFlowPalette = { open: openPalette, close: closePalette };
})();
