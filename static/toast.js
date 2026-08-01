(function () {
    function dismissAlert(el) {
        el.style.transition = 'opacity .4s ease, transform .4s ease';
        el.style.opacity = '0';
        el.style.transform = 'translateY(-8px)';
        setTimeout(function () { el.remove(); }, 400);
    }
    function init() {
        document.querySelectorAll('.app-alerts .alert').forEach(function (alert) {
            setTimeout(function () { dismissAlert(alert); }, 2000);
        });
    }
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
