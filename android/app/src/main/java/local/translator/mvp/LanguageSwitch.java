package local.translator.mvp;

/** Pure route/source selection for changing the non-Russian language in a conversation. */
final class LanguageSwitch {
    private LanguageSwitch() { }

    static String russianSource(boolean pendingActive, String pendingRoute, String pendingSource,
                                String completedRoute, String completedSource, String completedTranslation) {
        if (pendingActive && startsWithRussian(pendingRoute) && hasText(pendingSource)) return pendingSource.trim();
        if (startsWithRussian(completedRoute)) return nonEmpty(completedSource);
        if (endsWithRussian(completedRoute)) return nonEmpty(completedTranslation);
        return null;
    }

    static String routeForBase(String baseLanguage) {
        if (!"zh".equals(baseLanguage) && !"en".equals(baseLanguage)) return null;
        return "ru-" + baseLanguage;
    }

    static String languagePair(String route) {
        if ("ru-zh".equals(route) || "zh-ru".equals(route)) return "zh ↔ ru";
        if ("ru-en".equals(route) || "en-ru".equals(route)) return "en ↔ ru";
        return route == null ? "" : route;
    }

    private static boolean startsWithRussian(String route) { return route != null && route.startsWith("ru-"); }
    private static boolean endsWithRussian(String route) { return route != null && route.endsWith("-ru"); }
    private static boolean hasText(String text) { return text != null && !text.trim().isEmpty(); }
    private static String nonEmpty(String text) { return hasText(text) ? text.trim() : null; }
}
