/* Applies the saved look (dark or light, animation on or off) before the page paints, so there is no flash. */
(function () {
  try {
    var root = document.documentElement;
    if (localStorage.getItem("jagric_theme") === "light") root.setAttribute("data-theme", "light");
    if (localStorage.getItem("jagric_motion") === "off") root.setAttribute("data-motion", "off");
  } catch (error) {
    /* storage blocked: keep the default dark look */
  }
})();
