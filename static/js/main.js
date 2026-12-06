// main.js — students will add JavaScript here as features are built

// Analytics "Notify me" form: no backend yet, so just swap in the
// confirmation message on submit (matches the design's success state).
(function () {
    var form = document.getElementById("analytics-notify-form");
    var success = document.getElementById("analytics-notify-success");
    if (!form || !success) return;

    form.addEventListener("submit", function (event) {
        event.preventDefault();
        form.hidden = true;
        form.style.display = "none";
        success.hidden = false;
    });
})();
