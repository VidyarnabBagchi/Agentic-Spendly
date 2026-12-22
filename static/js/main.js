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

// Forms marked data-confirm (e.g. "Delete" on the profile page) ask
// before submitting; cancelling the dialog stops the submission.
document.addEventListener("submit", function (event) {
    var form = event.target;
    var message = form.getAttribute && form.getAttribute("data-confirm");
    if (message && !window.confirm(message)) {
        event.preventDefault();
    }
});
