"use strict";

window.privacyPortal = (() => {
  const dialog = $("privacy-review");
  const stage = $("privacy-stage");
  const viewport = $("privacy-viewport");
  const maskForm = $("privacy-mask-form");
  const photoImage = $("privacy-photo");
  const choices = $("privacy-gallery");
  const filter = $("privacy-filter");
  const pageSize = 100;
  let context, gallery, photo, offset = 0, zoom = 1, map, markers, drag, version, busy = false;
  let photoRequest = 0;

  function message(value) { $("privacy-review-status").textContent = value; }
  function attempt(work) {
    return async event => {
      try { await work(event); }
      catch (error) { message(error.message); }
    };
  }
  function element(tag, text) {
    const item = document.createElement(tag);
    item.textContent = text;
    return item;
  }
  function option(value, label) {
    const item = element("option", label);
    item.value = value;
    return item;
  }

  function url() {
    return context.path + "/privacy/" + gallery.job + "/photos/" + photo.sequence;
  }

  async function attach(next, registry) {
    const installed = registry.find(item => item.module_id === "privacy-protection" && item.enabled);
    $("privacy-tools").hidden = !installed;
    if (!installed) return;
    if (context === next && version === installed.version) return;
    context = next;
    version = installed.version;
    $("privacy-selection").value = "";
    const requested = context;
    try {
      const [status, summary] = await Promise.all([
        api(root + "/privacy/status"), api(context.path + "/privacy/photos?limit=1")
      ]);
      if (context !== requested) return;
      $("privacy-automatic").checked = summary.automatic;
      const counts = summary.statistics;
      $("privacy-readiness").textContent = [
        status.available ? status.model.name + " verified" : "Provision the pinned ONNX model in the model directory",
        status.processed_surveys + "/" + status.surveys + " surveys processed",
        counts.total + " photos", counts.unprocessed + " awaiting processing", counts.pending + " awaiting review",
        counts.approved + " approved", counts.faces + " faces", counts.license_plates + " licence plates"
      ].join(" · ");
    } catch (error) {
      if (context === requested) $("privacy-readiness").textContent = error.message;
    }
  }

  function attachMap() {
    if (!map) {
      map = L.map("privacy-map", {scrollWheelZoom: false}).setView([0, 0], 2);
      markers = L.featureGroup().addTo(map);
    }
    map.invalidateSize();
    markers.clearLayers();
    for (const entry of gallery.photos) {
      const marker = L.circleMarker([entry.lat, entry.lon], {radius: 5,
        color: entry.state === "approved" ? "#14b8a6" : "#3b82f6"}).addTo(markers);
      marker.bindTooltip("Photo " + entry.sequence);
      marker.on("click", attempt(() => loadPhoto(entry.sequence)));
    }
    if (gallery.photos.length) map.fitBounds(markers.getBounds().pad(0.2), {maxZoom: 19});
  }

  async function loadGallery(preferred) {
    const requested = context;
    const result = await api(context.path + "/privacy/photos?" + new URLSearchParams(
      {limit: pageSize, offset, filter: filter.value}));
    if (requested !== context || !dialog.open) return;
    if (!result.photos.length && offset > 0) {
      offset = Math.max(0, offset - pageSize);
      return loadGallery(preferred);
    }
    gallery = result;
    choices.replaceChildren(...result.photos.map(item => option(item.sequence,
      "Photo " + item.sequence + " · " + item.state + " · " + item.faces + " F / " + item.plates + " P")));
    $("privacy-page-back").disabled = offset === 0;
    $("privacy-page-next").disabled = offset + pageSize >= result.matched;
    attachMap();
    const stats = result.statistics;
    message(result.matched + " matching · " + stats.pending + " awaiting review · " + stats.approved + " approved");
    const chosen = result.photos.find(item => item.sequence === preferred) || result.photos[0];
    $("privacy-photo-panel").hidden = !chosen;
    if (chosen) await loadPhoto(chosen.sequence);
    else {
      photo = undefined;
      ++photoRequest;
    }
  }

  function coordinates() { return ["left", "top", "right", "bottom"].map(key => maskForm.elements.namedItem(key)); }

  function preview(reloadImage = true) {
    const boxList = $("privacy-boxes");
    previewDraft();
    const selected = $("privacy-mask").value;
    boxList.replaceChildren();
    if (reloadImage) {
      photoImage.src = url() + ($("privacy-original").checked || !photo.has_output ? "/original" : "/protected") +
        "?generation=" + (photo.generation || "original");
      stage.style.width = zoom * 100 + "%";
    }
    if (!photo.width || !photo.height) return;
    for (const box of photo.boxes) {
      const [x, y, right, bottom] = box.bbox;
      const overlay = element("button", "");
      overlay.type = "button";
      overlay.className = "privacy-box " + box.class + (selected === box.id ? " selected" : "");
      overlay.title = box.class.replace("_", " ") + " · " + box.source +
        (box.confidence === null ? "" : " · " + (box.confidence * 100).toFixed(0) + "%");
      overlay.setAttribute("aria-label", overlay.title);
      Object.assign(overlay.style, {left: x / photo.width * 100 + "%", top: y / photo.height * 100 + "%",
        width: (right - x) / photo.width * 100 + "%", height: (bottom - y) / photo.height * 100 + "%"});
      overlay.onclick = () => {
        $("privacy-mask").value = box.id;
        selectMask();
      };
      boxList.append(overlay);
    }
  }

  function selectMask() {
    const box = photo.boxes.find(item => item.id === $("privacy-mask").value);
    coordinates().forEach((field, index) => { field.value = box?.bbox[index] ?? ""; });
    if (box) $("privacy-kind").value = box.class;
    $("privacy-remove").disabled = !box;
    preview(false);
  }

  function setPhoto(data, sequence) {
    const previous = photo?.sequence;
    photo = {...data, sequence};
    if (sequence !== previous) {
      zoom = 1;
      viewport.scrollTop = viewport.scrollLeft = 0;
    }
    choices.value = sequence;
    $("privacy-previous").disabled = choices.selectedIndex <= 0;
    $("privacy-next").disabled = choices.selectedIndex >= choices.options.length - 1;
    $("privacy-photo-status").textContent = ["Photo " + sequence, photo.state.replace("_", " "),
      photo.class_coverage?.length === 1 ? "One detection class enabled. Approval requires both." : "", photo.error]
      .filter(Boolean).join(" · ");
    const canEdit = photo.width && !["failed", "reprocess"].includes(photo.state);
    maskForm.hidden = !canEdit;
    $("privacy-approve").disabled = !photo.has_output || !canEdit || photo.class_coverage?.length !== 2;
    $("privacy-reject").disabled = !photo.generation;
    $("privacy-regenerate").disabled = !photo.width;
    $("privacy-reprocess").disabled = !photo.generation;
    $("privacy-mask").replaceChildren(option("", "New mask"), ...photo.boxes.map((item, index) =>
      option(item.id, (index + 1) + " · " + item.class.replace("_", " ") + " · " + item.source +
        (item.confidence === null ? "" : " · " + (item.confidence * 100).toFixed(0) + "%"))));
    selectMask();
    preview();
  }

  async function loadPhoto(sequence) {
    const request = ++photoRequest;
    const data = await api(context.path + "/privacy/" + gallery.job + "/photos/" + sequence);
    if (request === photoRequest && dialog.open) setPhoto(data, sequence);
  }

  async function change(action, extra = {}) {
    if (busy || !photo?.generation) return;
    busy = true;
    const sequence = photo.sequence, target = url(), generation = photo.generation;
    try {
      const updated = await api(target, "PATCH", {action, generation, ...extra});
      if (dialog.open && photo.sequence === sequence && url() === target) {
        await loadGallery(sequence);
        if (photo?.sequence === sequence) setPhoto(updated, sequence);
        message("Photo " + sequence + " saved · " + updated.state);
        if (shownRun === gallery.job) await showRun(shownRun, survey, true);
      }
    } finally { busy = false; }
  }

  function navigate(delta) {
    const destination = choices.options[choices.selectedIndex + delta];
    if (destination) return loadPhoto(Number(destination.value));
  }
  function zoomBy(delta) {
    zoom = Math.min(4, Math.max(1, zoom + delta));
    stage.style.width = zoom * 100 + "%";
  }

  const openReview = attempt(async () => {
    dialog.showModal();
    offset = 0;
    await loadGallery();
  });
  $("privacy-review-open").onclick = $("privacy-map-review").onclick = openReview;
  $("privacy-close").onclick = () => dialog.close();
  dialog.addEventListener("close", () => { ++photoRequest; photo = undefined; });
  $("privacy-automatic").onchange = attempt(async event => {
    try {
      await api(context.path + "/privacy/automatic", "PUT", {enabled: event.target.checked});
      await refresh();
    } catch (error) {
      event.target.checked = !event.target.checked;
      $("privacy-readiness").textContent = error.message;
    }
  });
  filter.onchange = attempt(() => { offset = 0; return loadGallery(); });
  $("privacy-page-back").onclick = attempt(() => { offset -= pageSize; return loadGallery(); });
  $("privacy-page-next").onclick = attempt(() => { offset += pageSize; return loadGallery(); });
  choices.onchange = attempt(() => loadPhoto(Number(choices.value)));
  $("privacy-original").onchange = () => preview();
  $("privacy-mask").onchange = selectMask;
  $("privacy-previous").onclick = attempt(() => navigate(-1));
  $("privacy-next").onclick = attempt(() => navigate(1));
  $("privacy-zoom-out").onclick = () => zoomBy(-0.5);
  $("privacy-zoom-in").onclick = () => zoomBy(0.5);
  $("privacy-queue-photo").onclick = () => {
    const item = [...$("module-choice").options].find(entry => entry.value.startsWith("privacy-protection/"));
    if (!item) return;
    $("module-choice").value = item.value;
    $("module-choice").dispatchEvent(new Event("change"));
    $("privacy-selection").value = String(photo.sequence);
    $("module-advanced-settings").open = true;
    dialog.close();
    $("module-run").focus();
  };
  for (const action of ["regenerate", "approve", "reject", "reprocess", "remove"]) {
    $("privacy-" + action).onclick = attempt(() => change(action,
      action === "remove" ? {mask: $("privacy-mask").value} : {}));
  }
  maskForm.onsubmit = attempt(event => {
    event.preventDefault();
    const mask = $("privacy-mask").value;
    return change(mask ? "update" : "add", {mask: mask || null, kind: $("privacy-kind").value,
      bbox: coordinates().map(field => Number(field.value))});
  });
  dialog.addEventListener("keydown", attempt(event => {
    if (event.target.matches("input, select, textarea") || event.target.closest(".leaflet-container")) return;
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      event.stopPropagation();
      return navigate(event.key === "ArrowLeft" ? -1 : 1);
    }
  }));

  const draw = $("privacy-draw");
  function drawing(active) { draw.setAttribute("aria-pressed", String(active)); stage.classList.toggle("drawing", active); }
  draw.onclick = () => drawing(draw.getAttribute("aria-pressed") !== "true");
  function pixel(event) {
    const rect = photoImage.getBoundingClientRect();
    return [Math.round(Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)) * photo.width),
      Math.round(Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height)) * photo.height)];
  }
  function drawBounds([x, y], [right, bottom]) {
    return [Math.min(x, right), Math.min(y, bottom), Math.max(x, right), Math.max(y, bottom)];
  }
  function previewDraft(bounds = coordinates().map(field => field.valueAsNumber)) {
    const draft = $("privacy-draft-box");
    const [left, top, right, bottom] = bounds;
    draft.hidden = !photo?.width || !photo.height || !bounds.every(Number.isFinite) ||
      right <= left || bottom <= top;
    if (draft.hidden) return;
    Object.assign(draft.style, {
      left: left / photo.width * 100 + "%", top: top / photo.height * 100 + "%",
      width: (right - left) / photo.width * 100 + "%", height: (bottom - top) / photo.height * 100 + "%"
    });
  }
  maskForm.addEventListener("input", event => {
    if (coordinates().includes(event.target)) previewDraft();
  });
  stage.onpointerdown = event => {
    if (event.button !== 0 || event.target.closest("button")) return;
    const active = stage.classList.contains("drawing") && photo?.width;
    drag = active ? {from: pixel(event)} : {x: event.clientX, y: event.clientY,
      left: viewport.scrollLeft, top: viewport.scrollTop};
    stage.setPointerCapture(event.pointerId);
  };
  stage.onpointermove = event => {
    if (drag?.from) previewDraft(drawBounds(drag.from, pixel(event)));
    else if (drag) {
      viewport.scrollLeft = drag.left - (event.clientX - drag.x);
      viewport.scrollTop = drag.top - (event.clientY - drag.y);
    }
  };
  stage.onpointerup = event => {
    if (drag?.from) {
      const bounds = drawBounds(drag.from, pixel(event));
      coordinates().forEach((field, index) => {
        field.value = bounds[index];
      });
      drawing(false);
      previewDraft(bounds);
      message("Box drawn. Choose Save mask to apply it.");
    }
    drag = undefined;
  };
  stage.onpointercancel = () => { drag = undefined; drawing(false); previewDraft(); };
  photoImage.onerror = () => message("The selected photo variant is unavailable.");

  return {
    attach,
    detach() {
      if (dialog.open) dialog.close();
      context = gallery = photo = undefined;
      $("privacy-tools").hidden = true;
    },
    runs(list) {
      list = list.filter(run => run.module_id === "privacy-protection");
      if (list[0]?.state === "completed" && dialog.open && !busy && !gallery) attempt(loadGallery)();
    },
    selection(module) {
      const entered = $("privacy-selection").value;
      if (module !== "privacy-protection" || !entered.trim()) return {};
      const photos = entered.split(",").map(item => item.trim()).filter(Boolean).map(Number);
      return photos.length ? {photos} : {};
    }
  };
})();
