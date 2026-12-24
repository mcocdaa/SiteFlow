(function () {
  "use strict";

  var csrfMeta = document.querySelector('meta[name="csrf"]');
  var CSRF = csrfMeta ? csrfMeta.getAttribute("content") : "";

  function t(key, vars, fallback) {
    if (window.SiteFlowI18n && window.SiteFlowI18n.t) {
      return window.SiteFlowI18n.t(key, vars);
    }
    return fallback || key;
  }

  function api(method, path, body) {
    var options = { method: method, headers: { "X-CSRF-Token": CSRF } };
    if (body !== undefined) {
      options.body = JSON.stringify(body);
      options.headers["Content-Type"] = "application/json";
    }
    return fetch("/api/admin" + path, options).then(function (response) {
      return response.json().then(function (data) {
        if (!response.ok || data.ok === false) {
          var rawErr = data.error ? (window.SiteFlowI18n ? window.SiteFlowI18n.translateText(data.error) : data.error) : t("js.req_failed", null, "请求失败");
          throw new Error(rawErr);
        }
        return data;
      });
    });
  }

  function refresh() { location.reload(); }

  function toast(text, type, key) {
    if (window.SiteFlowToast && window.SiteFlowToast.show) {
      window.SiteFlowToast.show(text, { type: type || "info", key: key || "" });
    }
  }

  function refreshWithToast(key, fallback) {
    if (window.SiteFlowToast && window.SiteFlowToast.queue) {
      window.SiteFlowToast.queue(t(key, null, fallback), { type: "success", key: key });
    }
    refresh();
  }

  function onError(error) {
    var msg = (error && error.message) ? error.message : String(error);
    if (window.SiteFlowI18n && window.SiteFlowI18n.translateText) {
      msg = window.SiteFlowI18n.translateText(msg);
    }
    if (window.SiteFlowToast && window.SiteFlowToast.show) {
      window.SiteFlowToast.show(msg, { type: "error" });
    } else {
      alert(msg);
    }
  }

  var dropzone = document.getElementById("dropzone");
  var fileInput = document.getElementById("file-input");

  var uploading = false;
  var results = document.getElementById("upload-results");
  var retry = document.getElementById("retry-uploads");
  var failedFiles = new Map();

  document.querySelectorAll('[data-action="show-create"]').forEach(function (button) {
    button.addEventListener("click", function () {
      var panel = document.getElementById(button.dataset.panel);
      var open = panel.hidden;
      document.querySelectorAll(".create-panel").forEach(function (item) { item.hidden = true; });
      document.querySelectorAll('[data-action="show-create"]').forEach(function (item) {
        item.setAttribute("aria-expanded", "false");
      });
      panel.hidden = !open;
      button.setAttribute("aria-expanded", String(open));
      if (open && panel.id === "link-panel") panel.querySelector("input").focus();
    });
  });

  if (dropzone) {
    dropzone.addEventListener("click", function () { if (!uploading) fileInput.click(); });
    dropzone.addEventListener("dragover", function (event) {
      event.preventDefault();
      dropzone.classList.add("active");
    });
    dropzone.addEventListener("dragleave", function () { dropzone.classList.remove("active"); });
    dropzone.addEventListener("drop", function (event) {
      event.preventDefault();
      dropzone.classList.remove("active");
      uploadFiles(Array.from(event.dataTransfer.files));
    });
    fileInput.addEventListener("change", function () {
      uploadFiles(Array.from(fileInput.files));
      fileInput.value = "";
    });
    retry.addEventListener("click", function () { retryUploads(Array.from(failedFiles.keys())); });
    results.addEventListener("click", function (event) {
      var item = event.target.closest(".upload-result");
      if (!item) return;
      if (event.target.closest(".upload-copy")) copyUploadLink(item);
      if (event.target.closest(".upload-retry")) retryUploads([item]);
      if (event.target.closest(".upload-dismiss")) {
        failedFiles.delete(item);
        item.remove();
        retry.hidden = failedFiles.size < 2;
        dropzone.focus();
      }
    });
    results.addEventListener("animationend", function (event) {
      if (event.animationName === "upload-collapse") event.target.remove();
    });
    window.addEventListener("siteflow:langchange", function () {
      Array.from(results.children).forEach(labelUpload);
      window.SiteFlowTooltip.refresh();
    });
  }

  function parentId() {
    var value = document.body.getAttribute("data-parent-id");
    return value ? parseInt(value, 10) : null;
  }

  function uploadFile(file, onProgress) {
    return new Promise(function (resolve, reject) {
      var form = new FormData();
      form.append("file", file);
      var parent = parentId();
      if (parent) form.append("parent_id", String(parent));
      var xhr = new XMLHttpRequest();
      xhr.open("POST", "/api/admin/projects/upload");
      xhr.setRequestHeader("X-CSRF-Token", CSRF);
      xhr.responseType = "json";
      xhr.timeout = 300000;
      xhr.upload.onprogress = function (event) {
        if (event.lengthComputable && event.loaded < event.total) {
          onProgress(Math.floor(event.loaded / event.total * 100));
        }
      };
      xhr.upload.onload = function () { onProgress(100); };
      xhr.onload = function () {
        var data = xhr.response;
        if (xhr.status >= 200 && xhr.status < 300 && data && data.ok && data.project && data.project.slug) {
          resolve(data.project);
        } else {
          reject(new Error((data && data.error) || "js.upload_failed"));
        }
      };
      xhr.onerror = xhr.ontimeout = function () { reject(new Error("js.network_error")); };
      xhr.send(form);
    });
  }

  function labelUpload(item) {
    var name = item.querySelector(".upload-name").textContent;
    var message = item.querySelector(".upload-message");
    function action(selector, key) {
      var control = item.querySelector(selector);
      control.dataset.hoverTip = t(key);
      control.setAttribute("aria-label", t(key) + " " + name);
    }
    if (item.classList.contains("is-success")) {
      var copied = item.classList.contains("is-copied");
      var manual = item.querySelector("input");
      action(".upload-copy", copied ? "admin.link_copied" : "admin.copy_link");
      action("a", "row.view");
      manual.setAttribute("aria-label", t("admin.copy_manually"));
      message.classList.toggle("sf-sr-only", manual.hidden);
      message.textContent = manual.hidden
        ? t(copied ? "admin.link_copied" : "admin.upload_success")
        : t("admin.copy_manually");
    } else if (item.classList.contains("is-error")) {
      var error = item.dataset.error;
      message.textContent = error === "js.network_error" || error === "js.upload_failed"
        ? t(error) : window.SiteFlowI18n.translateText(error);
      var retryButton = item.querySelector(".upload-retry");
      retryButton.textContent = t("admin.retry_upload");
      retryButton.setAttribute("aria-label", retryButton.textContent + " " + name);
      action(".upload-dismiss", "admin.dismiss_upload");
    } else if (item.classList.contains("is-processing")) {
      message.textContent = t("admin.processing");
    }
  }

  async function copyUploadLink(item) {
    var url = item.querySelector("a").href;
    var field = item.querySelector("input");
    function feedback(copied) {
      clearTimeout(item.copyTimer);
      item.classList.toggle("is-copied", copied);
      labelUpload(item);
      window.SiteFlowTooltip.refresh();
    }
    try {
      await navigator.clipboard.writeText(url);
    } catch (error) {
      field.value = url;
      field.hidden = false;
      feedback(false);
      field.focus();
      field.select();
      return;
    }
    field.hidden = true;
    feedback(true);
    item.copyTimer = setTimeout(function () { feedback(false); }, 1800);
  }

  async function uploadOne(file) {
    var item = document.getElementById("upload-result-template").content.firstElementChild.cloneNode(true);
    var progress = item.querySelector("progress");
    var percent = item.querySelector(".upload-progress span");
    item.querySelector(".upload-name").textContent = file.name;
    progress.setAttribute("aria-label", file.name);
    results.append(item);
    function showProgress(value) {
      if (value < 100) {
        progress.value = value;
        percent.textContent = value + "%";
      } else {
        item.classList.add("is-processing");
        labelUpload(item);
      }
    }
    var project;
    try {
      project = await uploadFile(file, showProgress);
    } catch (error) {
      failedFiles.set(item, file);
      item.classList.add("is-error");
      item.dataset.error = error.message;
      item.querySelector(".upload-recovery").hidden = false;
    }
    if (project) {
      item.classList.add("is-success");
      item.querySelector("a").href = "/projects/" + project.slug + "/";
      item.querySelector(".upload-actions").hidden = false;
    }
    item.classList.remove("is-processing");
    item.querySelector(".upload-progress").remove();
    labelUpload(item);
  }

  function retryUploads(items) {
    if (uploading) return;
    var files = items.map(function (item) { return failedFiles.get(item); });
    items.forEach(function (item) {
      failedFiles.delete(item);
      item.remove();
    });
    uploadFiles(files);
  }

  async function uploadFiles(files) {
    if (uploading || !files.length) return;
    uploading = true;
    dropzone.disabled = true;
    results.classList.remove("is-synced");
    retry.hidden = true;
    try {
      for (var file of files) await uploadOne(file);
      var response = await fetch(location.href);
      if (!response.ok) throw new Error(t("js.req_failed"));
      var html = new DOMParser().parseFromString(await response.text(), "text/html");
      var list = html.getElementById("project-list");
      if (!list) throw new Error(t("js.req_failed"));
      document.getElementById("project-list").replaceWith(list);
      if (window.SiteFlowI18n) window.SiteFlowI18n.applyI18n();
      results.classList.add("is-synced");
    } catch (error) { onError(error); }
    finally {
      uploading = false;
      dropzone.disabled = false;
      retry.hidden = failedFiles.size < 2;
    }
  }

  window.addEventListener("beforeunload", function (event) {
    if (uploading) { event.preventDefault(); event.returnValue = ""; }
  });

  document.addEventListener("change", function (event) {
    var input = event.target;
    if (!input.matches('input[type="file"][name="cover"]')) return;
    var picker = input.closest(".file-picker");
    var label = picker ? picker.querySelector(".file-name") : null;
    if (label) label.textContent = input.files.length ? input.files[0].name : t("row.no_file", null, "未选择");
  });

  var linkUrl = document.getElementById("link-url");
  if (linkUrl) {
    document.getElementById("link-panel").addEventListener("submit", function (event) {
      event.preventDefault();
      var url = linkUrl.value.trim();
      if (!url) return;
      var button = this.querySelector("button");
      button.disabled = true;
      api("POST", "/projects/link", { url: url, parent_id: parentId() })
        .then(function () { refreshWithToast("admin.toast_link_added", "链接作品已添加"); })
        .catch(onError)
        .finally(function () { button.disabled = false; });
    });
  }

  document.addEventListener("click", function (event) {
    var fileButton = event.target.closest(".file-button");
    if (fileButton) {
      var fileInput = fileButton.closest(".file-picker").querySelector('input[type="file"]');
      if (fileInput) fileInput.click();
      return;
    }
    var button = event.target.closest("[data-action]");
    if (!button) return;
    var action = button.getAttribute("data-action");
    var row = button.closest(".row");
    var id = row ? row.getAttribute("data-id") : null;

    if (action === "create-app") {
      var appType = button.getAttribute("data-type");
      api("POST", "/projects/app", {
        type: appType,
        title: appType === "space" ? t("js.new_space_default", null, "新空间") : "",
        parent_id: parentId()
      }).then(function (data) {
        if (data.project && data.project.id) {
          location.href = "/admin/projects/" + data.project.id;
          return;
        }
        refresh();
      }).catch(onError);
      return;
    }
    if (action === "logout") {
      fetch("/logout", {
        method: "POST",
        headers: { "X-CSRF-Token": CSRF },
        redirect: "follow"
      })
        .then(refresh)
        .catch(onError);
      return;
    }
    if (action === "copy-api-token") {
      var tokenVal = button.getAttribute("data-token") || "";
      var labelSpan = button.querySelector("span");
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(tokenVal).then(function () {
          toast(t("js.api_copied", null, "已复制密钥"), "success", "js.api_copied");
          if (labelSpan) labelSpan.textContent = t("js.api_copied", null, "已复制密钥");
          setTimeout(function () {
            if (labelSpan) labelSpan.textContent = t("admin.copy_api_key", null, "复制 API 密钥");
          }, 1800);
        }).catch(onError);
      }
      return;
    }
    if (!row) return;


    if (action === "edit") {
      var editor = row.querySelector(".editor");
      editor.hidden = !editor.hidden;
    } else if (action === "remove-cover") {
      api("DELETE", "/projects/" + id + "/cover")
        .then(function () { refreshWithToast("admin.toast_cover_removed", "已恢复默认封面"); })
        .catch(onError);
    } else if (action === "clear-password") {
      if (confirm(t("js.confirm_clear_pwd", null, "确定清除此作品的访问密码？清除后任何人均可公开直接访问。"))) {
        api("PATCH", "/projects/" + id, { password: "" })
          .then(function () { refreshWithToast("admin.toast_pwd_cleared", "已清除访问密码"); })
          .catch(onError);
      }
    } else if (action === "save") {
      var titleInput = row.querySelector('[name="title"]');
      var descInput = row.querySelector('[name="description"]');
      function canonicalVal(inp) {
        if (!inp) return "";
        var v = inp.value;
        if (inp.dataset && inp.dataset.enVal && inp.dataset.zhVal && v.trim() === inp.dataset.enVal.trim() && !inp.dataset.userEdited) {
          return inp.dataset.zhVal;
        }
        return v;
      }
      var payload = {
        title: canonicalVal(titleInput),
        description: canonicalVal(descInput)
      };
      var urlInput = row.querySelector('[name="url"]');
      if (urlInput) payload.url = urlInput.value;
      var pwdInput = row.querySelector('[name="password"]');
      if (pwdInput && pwdInput.value.trim() !== "") {
        payload.password = pwdInput.value.trim();
      }
      button.disabled = true;
      api("PATCH", "/projects/" + id, payload)
        .then(function () {
          var coverInput = row.querySelector('[name="cover"]');
          if (!coverInput.files.length) return;
          var coverForm = new FormData();
          coverForm.append("file", coverInput.files[0]);
          return fetch("/api/admin/projects/" + id + "/cover", {
            method: "POST",
            headers: { "X-CSRF-Token": CSRF },
            body: coverForm
          }).then(function (response) {
            return response.json().catch(function () { return {}; }).then(function (data) {
              if (!response.ok || data.ok === false) {
                var rawErr = data.error ? (window.SiteFlowI18n ? window.SiteFlowI18n.translateText(data.error) : data.error) : t("js.cover_failed", null, "封面上传失败");
                throw new Error(rawErr);
              }
            });
          });
        })
        .then(function () { refreshWithToast("admin.toast_saved", "作品信息已保存"); })
        .catch(onError)
        .finally(function () { button.disabled = false; });
    } else if (action === "toggle-pin") {
      var pinned = button.getAttribute("data-pinned") === "true";
      api("PATCH", "/projects/" + id, { pinned: !pinned })
        .then(function () {
          refreshWithToast(pinned ? "admin.toast_unpinned" : "admin.toast_pinned", pinned ? "已取消置顶" : "已置顶");
        })
        .catch(onError);
    } else if (action === "toggle-visible") {
      var visible = button.getAttribute("data-visible") === "true";
      api("PATCH", "/projects/" + id, { visible: !visible })
        .then(function () {
          refreshWithToast(visible ? "admin.toast_hidden" : "admin.toast_shown", visible ? "已隐藏作品" : "已设为公开显示");
        })
        .catch(onError);
    } else if (action === "move-up") {
      api("POST", "/projects/" + id + "/move", { direction: "up" }).then(refresh).catch(onError);
    } else if (action === "move-down") {
      api("POST", "/projects/" + id + "/move", { direction: "down" }).then(refresh).catch(onError);
    } else if (action === "delete") {
      if (confirm(t("js.confirm_delete", null, "确定删除该作品？文件将一并删除，不可恢复。"))) {
        api("DELETE", "/projects/" + id)
          .then(function () { refreshWithToast("admin.toast_deleted", "作品已删除"); })
          .catch(onError);
      }
    }
  });
})();
