package local.translator.mvp;

/** User-facing receiver text for the actual pending request phase. */
final class PendingTranslationPresentation {
    enum Phase { IDLE, ACTIVE, WAITING_NETWORK, FAILED }
    private PendingTranslationPresentation() { }

    static String receiverText(Phase phase, boolean russianReceiver, boolean englishBase) {
        if (phase == Phase.ACTIVE) return russianReceiver ? "Перевод выполняется…" : (englishBase ? "Translating the new phrase…" : "正在翻译新一轮语音…");
        if (phase == Phase.FAILED) return russianReceiver ? "Ошибка перевода · исправьте текст или повторите" : (englishBase ? "Translation failed · edit or retry" : "翻译失败 · 修改原文或重试");
        if (russianReceiver) return "Ожидание точки доступа Mac · повторите перевод";
        return englishBase ? "Waiting for Mac hotspot · retry translation" : "等待 Mac 热点 · 点击重试翻译";
    }
}
