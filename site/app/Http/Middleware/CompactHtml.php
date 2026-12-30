<?php

namespace App\Http\Middleware;

use Closure;
use Illuminate\Http\Request;
use Illuminate\Http\Response as IlluminateResponse;
use Symfony\Component\HttpFoundation\Response;

/**
 * Сжимает пробелы между тегами HTML-страниц: из-за вложенных @if/@foreach в Blade до половины
 * страницы было отступами (список записей — 148 КБ из 315). Браузер разбирает меньше, по сети — меньше.
 *
 * Между тегами остаётся один перенос строки (пробел между инлайн-элементами не теряется).
 * Не трогается содержимое <pre>, <textarea> и <script> — там пробелы значимы.
 */
class CompactHtml
{
    private const KEEP = '~(<(pre|textarea|script)\b[^>]*>.*?</\2>)~is';

    public function handle(Request $request, Closure $next): Response
    {
        $response = $next($request);

        if (! $response instanceof IlluminateResponse || $response->getStatusCode() !== 200
            || ! str_contains((string) $response->headers->get('Content-Type'), 'text/html')) {
            return $response;
        }

        $html = $response->getContent();
        if (! is_string($html) || $html === '') return $response;

        // setContent(string) затирает исходный объект шаблона — возвращаем его (viewData в тестах, слушатели)
        $original = $response->getOriginalContent();
        $response->setContent(self::compact($html));
        $response->original = $original;

        return $response;
    }

    public static function compact(string $html): string
    {
        $parts = preg_split(self::KEEP, $html, -1, PREG_SPLIT_DELIM_CAPTURE);
        if ($parts === false) return $html;

        $out = '';
        // preg_split с двумя группами: [текст, защищённый блок, имя тега, текст, …]
        for ($i = 0, $n = count($parts); $i < $n; $i += 3) {
            // Только пробелы МЕЖДУ тегами («>   <» → «>⏎<»): текст записей (в т.ч. с pre-wrap — абзацы заметок)
            // не трогается — в нём «>» всегда экранирован. Перенос строки оставляем: пробел между инлайн-тегами значим.
            // На стыке с защищённым блоком соседний тег («</pre>», «<script>») — в другой части: край тоже считается тегом
            $text = preg_replace('~>\s+<~', ">\n<", $parts[$i]) ?? $parts[$i];
            if ($i > 0) $text = preg_replace('~^\s+<~', "\n<", $text) ?? $text;
            if (isset($parts[$i + 1])) $text = preg_replace('~>\s+$~', ">\n", $text) ?? $text;
            $out .= $text;
            if (isset($parts[$i + 1])) $out .= $parts[$i + 1];
        }

        return $out;
    }
}
