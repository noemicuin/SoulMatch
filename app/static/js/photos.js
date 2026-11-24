// Photo flicker for swipe cards. Delegated, so it also works on cards HTMX swaps in.
(function () {
  document.addEventListener("click", function (ev) {
    var btn = ev.target.closest ? ev.target.closest(".photo-nav") : null;
    if (!btn) return;
    var box = btn.closest(".card-photos");
    if (!box) return;
    var photos = box.querySelectorAll(".card-photo");
    var dots = box.querySelectorAll(".dot");
    var current = 0;
    for (var i = 0; i < photos.length; i++) if (photos[i].classList.contains("active")) current = i;
    var next = (current + (btn.classList.contains("next") ? 1 : -1) + photos.length) % photos.length;
    photos[current].classList.remove("active");
    photos[next].classList.add("active");
    if (dots.length) { dots[current].classList.remove("active"); dots[next].classList.add("active"); }
  });
})();
