{{-- Оформленные темы (выбор — в переключателе тем; режимы — public/js/theme.js).
     Правила срабатывают только при html[data-ui-theme="…"], остальным темам не мешают.
     С сервера — только общая основа base.css; CSS и скрипт АКТИВНОЙ темы подключает theme.js
     (window.uiLoadSkin) по списку UI_SKIN_ASSETS — до первой отрисовки, без вспышки без стилей.
     Фоновые картинки темы — все файлы из public/img/themes/<тема>/ (jpg, png, webp),
     сменяются сами (public/js/skin-bg.js). Добавить картинку = положить файл в папку
     (список кешируется на 5 минут; сразу — `php artisan cache:clear`). --}}
@php
    // В кеше — относительные пути с ?v=: сайт открывают по разным адресам, полный URL строим на каждый запрос
    $skinFiles = \Illuminate\Support\Facades\Cache::remember('theme-skins:files:v4', 300, function () {
        $v = fn (string $rel) => $rel . '?v=' . @filemtime(public_path($rel));
        $skins = ['peaky', 'blueprint', 'minions', 'darkknight', 'pcb', 'terminal', 'bunker', 'cartoon', 'anime', 'newyear', 'winter', 'uti-v2', 'cosmos-flight'];
        $withJs = ['terminal', 'bunker', 'cartoon', 'anime', 'newyear', 'winter'];   // темы с «живыми» скриптами public/js/<тема>-skin.js

        $pools = $css = $js = [];
        foreach ($skins as $skin) {
            $files = array_filter(glob(public_path("img/themes/$skin/*")) ?: [], fn ($f) => preg_match('/\.(jpe?g|png|webp)$/i', $f));
            natsort($files);
            $pools[$skin] = array_values(array_map(
                fn ($f) => "img/themes/$skin/" . rawurlencode(basename($f)) . '?v=' . filemtime($f),
                $files
            ));
            $css[$skin] = $v("css/themes/$skin.css");
            $js[$skin] = in_array($skin, $withJs, true) ? [$v("js/$skin-skin.js")] : [];
        }

        return ['base' => $v('css/themes/base.css'), 'pools' => $pools, 'css' => $css, 'js' => $js, 'bg' => $v('js/skin-bg.js')];
    });
    $abs = fn (array $list) => array_map(fn ($rel) => asset($rel), $list);
    $skinPools = array_map($abs, $skinFiles['pools']);
    $skinLoad = ['css' => $abs($skinFiles['css']), 'js' => array_map($abs, $skinFiles['js']), 'bg' => asset($skinFiles['bg'])];
@endphp
<link rel="stylesheet" href="{{ asset($skinFiles['base']) }}">
<script>window.UI_SKIN_POOLS = @json($skinPools); window.UI_SKIN_ASSETS = @json($skinLoad); window.uiLoadSkin && window.uiLoadSkin();</script>
