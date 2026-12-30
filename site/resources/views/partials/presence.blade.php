@auth
{{-- Невидимая отметка «я на сайте» раз в минуту. На ней держатся: «в сети» в чате,
     защита «сотрудник занят» в формах, «Сейчас работают» на странице состояния сервера. --}}
<script>
(function () {
    var url = @json(route('worker-sessions.heartbeat'));
    function beat() {
        // общая обёртка запросов — public/js/interaction.js (фоновая, без курсора ожидания)
        Uti.request(url, { form: { _token: window.csrfToken ? window.csrfToken() : @json(csrf_token()) }, quiet: true, lock: 'heartbeat' });
    }
    beat();
    setInterval(beat, 60000);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) beat(); });
})();
</script>
@endauth
