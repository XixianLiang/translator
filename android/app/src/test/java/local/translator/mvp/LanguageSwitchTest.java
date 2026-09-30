package local.translator.mvp;

import org.junit.Test;
import static org.junit.Assert.*;

public class LanguageSwitchTest {
    @Test public void extractsRussianFromAllCompletedRoutes() {
        assertEquals("俄文源", LanguageSwitch.russianSource(false, null, null, "ru-zh", "俄文源", "中文译文"));
        assertEquals("俄文译", LanguageSwitch.russianSource(false, null, null, "zh-ru", "中文源", "俄文译"));
        assertEquals("Russian source", LanguageSwitch.russianSource(false, null, null, "ru-en", "Russian source", "English translation"));
        assertEquals("Russian translation", LanguageSwitch.russianSource(false, null, null, "en-ru", "English source", "Russian translation"));
    }

    @Test public void prefersPendingRussianTranscriptAndRetainsFailedDraft() {
        assertEquals("новая фраза", LanguageSwitch.russianSource(true, "ru-zh", " новая фраза ", "ru-zh", "старая", "旧译"));
        // A failed translation leaves the pending turn active and keeps its Russian source for retry/switch.
        assertEquals("черновик", LanguageSwitch.russianSource(true, "ru-en", "черновик", null, "", ""));
    }

    @Test public void nonRussianPendingRequestFallsBackToCompletedRussianOrNoSource() {
        assertEquals("old Russian", LanguageSwitch.russianSource(true, "zh-ru", "中文新句", "en-ru", "English", "old Russian"));
        assertNull(LanguageSwitch.russianSource(true, "zh-ru", "中文新句", null, "", ""));
        assertNull(LanguageSwitch.russianSource(false, null, null, null, "", ""));
    }

    @Test public void choosesNewRussianToBaseRouteAndRejectsUnknownLanguage() {
        assertEquals("ru-zh", LanguageSwitch.routeForBase("zh"));
        assertEquals("ru-en", LanguageSwitch.routeForBase("en"));
        assertNull(LanguageSwitch.routeForBase("ru"));
    }

    @Test public void marksTheOldLanguagePairForAllFourDirections() {
        assertEquals("zh ↔ ru", LanguageSwitch.languagePair("ru-zh"));
        assertEquals("zh ↔ ru", LanguageSwitch.languagePair("zh-ru"));
        assertEquals("en ↔ ru", LanguageSwitch.languagePair("ru-en"));
        assertEquals("en ↔ ru", LanguageSwitch.languagePair("en-ru"));
    }

    @Test public void pendingReceiverCopyMatchesRequestPhase() {
        assertEquals("Translating the new phrase…", PendingTranslationPresentation.receiverText(PendingTranslationPresentation.Phase.ACTIVE, false, true));
        assertEquals("Waiting for Mac hotspot · retry translation", PendingTranslationPresentation.receiverText(PendingTranslationPresentation.Phase.WAITING_NETWORK, false, true));
        assertEquals("Translation failed · edit or retry", PendingTranslationPresentation.receiverText(PendingTranslationPresentation.Phase.FAILED, false, true));
        assertEquals("等待 Mac 热点 · 点击重试翻译", PendingTranslationPresentation.receiverText(PendingTranslationPresentation.Phase.WAITING_NETWORK, false, false));
        assertEquals("Ожидание точки доступа Mac · повторите перевод", PendingTranslationPresentation.receiverText(PendingTranslationPresentation.Phase.WAITING_NETWORK, true, false));
    }
}
