// Bugema RMS - small UI helpers (no external libraries)
document.addEventListener("DOMContentLoaded", function () {
  var t = document.querySelector(".menu-toggle");
  if (t) t.addEventListener("click", function () { document.body.classList.toggle("nav-open"); });

  // Confirmation prompts for important actions
  document.querySelectorAll("[data-confirm]").forEach(function (el) {
    el.addEventListener("click", function (e) {
      if (!confirm(el.getAttribute("data-confirm"))) e.preventDefault();
    });
  });

  // Fill login form from demo account list
  document.querySelectorAll("[data-login]").forEach(function (b) {
    b.addEventListener("click", function () {
      document.querySelector("input[name=email]").value = b.getAttribute("data-login");
      document.querySelector("input[name=password]").value = b.getAttribute("data-pw");
    });
  });

  // Show chosen file name and size
  document.querySelectorAll("input[type=file]").forEach(function (inp) {
    inp.addEventListener("change", function () {
      var out = document.getElementById(inp.id + "-info");
      if (out && inp.files[0]) {
        var mb = (inp.files[0].size / 1048576).toFixed(2);
        out.textContent = inp.files[0].name + " (" + mb + " MB)" + (mb > 25 ? " — too large, max 25 MB" : "");
      }
    });
  });

  // Auto-hide success messages
  setTimeout(function () {
    document.querySelectorAll(".flash.success").forEach(function (f) { f.style.transition = "opacity .5s"; f.style.opacity = "0"; setTimeout(function(){ f.remove(); }, 500); });
  }, 6000);
});
