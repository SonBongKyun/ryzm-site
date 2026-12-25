// Marks the section on screen in the "On this page" list.
(function () {
  var links = Array.prototype.slice.call(document.querySelectorAll('.toc a'));
  var heads = links.map(function (a) { return document.getElementById(a.getAttribute('href').slice(1)); });
  if (!links.length || heads.indexOf(null) >= 0) return;
  var wide = matchMedia('(min-width: 1600px)'), queued = false;
  function mark() {
    queued = false;
    var at = -1;
    if (wide.matches) heads.forEach(function (h, i) { if (h.getBoundingClientRect().top < 200) at = i; });
    links.forEach(function (a, i) { if (i === at) a.setAttribute('aria-current', 'true'); else a.removeAttribute('aria-current'); });
  }
  function soon() { if (!queued) { queued = true; requestAnimationFrame(mark); } }
  addEventListener('scroll', soon, { passive: true });
  addEventListener('resize', soon);
  mark();
})();
