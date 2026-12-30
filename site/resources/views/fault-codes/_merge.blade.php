<dialog id="ft-combine" class="ui-card" aria-labelledby="ft-merge-title">
    <form method="POST" class="space-y-3">
        @csrf
        <h3 id="ft-merge-title" class="font-semibold">Объединение кодов</h3>
        <div id="ft-choice">
            <label class="block"><span class="ui-label">Чьё описание и раздел сохранить?</span>
                <input type="search" class="ui-input w-full" placeholder="Поиск по коду, описанию или разделу" autofocus>
            </label>
            <p class="text-xs">Действующие коды того же участка. Выбранные показаны первыми.</p>
            <div id="ft-options"></div>
        </div>
        <div id="ft-preview" hidden>
            <strong>Основа объединения</strong>
            <p id="ft-kept"></p>
            <button type="button" class="ui-btn ui-btn--ghost ui-btn--sm" id="ft-back">Выбрать другой</button>
            <label id="ft-number-mode" class="block"><input type="checkbox" id="ft-auto"> Назначить следующий номер раздела</label>
            <p class="font-semibold" id="ft-number" aria-live="polite"></p>
        </div>
        <strong id="ft-caption" class="block">Выбрано для объединения</strong>
        <ul id="ft-sources"></ul>
        <p id="ft-notice" hidden>В записях учёта и журнале брака останется итоговый номер. Дубли будут удалены вместе с их описаниями. Отменить объединение нельзя.</p>
        <div class="ft-line">
            <button class="ui-btn ui-btn--ghost" type="button" data-close>Отмена</button>
            <button class="ui-btn ui-btn--primary" type="submit" disabled>Подтвердить объединение</button>
        </div>
    </form>
</dialog>
