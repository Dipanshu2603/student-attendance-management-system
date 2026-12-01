(function () {
  // Login page: demo role buttons fill the form
document.querySelectorAll("[data-fill-user]").forEach(function (b) {
  b.addEventListener("click", function () {
    document.getElementById("username").value = b.dataset.fillUser;
    document.getElementById("password").value = b.dataset.fillPass;
    document.getElementById("password").focus();
  });
});

})();
(function () {
  // Confirm before destructive actions
  document.querySelectorAll("form[data-confirm]").forEach(function (f) {
    f.addEventListener("submit", function (e) {
      if (!window.confirm(f.dataset.confirm)) e.preventDefault();
    });
  });

  // Enrollment: select / clear all
  document.querySelectorAll("[data-check-all]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      document.querySelectorAll("input[name=student]").forEach(function (c) {
        c.checked = btn.dataset.checkAll === "true";
      });
    });
  });

  // Attendance marking: mark everyone + live tally
  var form = document.getElementById("mark-form");
  if (!form) return;
  var tally = document.getElementById("tally");
  function update() {
    var n = { P: 0, L: 0, A: 0 };
    form.querySelectorAll("input[type=radio]:checked").forEach(function (r) { n[r.value]++; });
    tally.textContent = n.P + " present, " + n.L + " late, " + n.A + " absent";
  }
  form.addEventListener("change", update);
  form.querySelectorAll("[data-mark-all]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      form.querySelectorAll("input[type=radio][value=" + btn.dataset.markAll + "]").forEach(function (r) { r.checked = true; });
      update();
    });
  });
  update();
})();
