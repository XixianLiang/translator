package local.translator.mvp;

/** Debug-only realistic content for checking the face-to-face result layout. */
public final class DebugPreview {
    private DebugPreview() { }
    public static void show(MainActivity activity) {
        boolean english = activity.getResources() != null && activity.isEnglishForPreview();
        String source = english
                ? "Please confirm: the train leaves at 18:45 from platform 3. If it is delayed, check the departure board and ask staff before changing platforms. Keep this ticket until the journey ends, and verify the date, station name, and destination printed on it."
                : "请确认：火车18:45从3号站台出发。如遇晚点，请查看站内公告并向工作人员确认后再更换站台。请保留车票直到行程结束，并核对票面日期、车站名称和目的地。";
        String translated = "Пожалуйста, уточните: поезд отправляется в 18:45 с платформы 3. При задержке проверьте табло и спросите сотрудников, прежде чем менять платформу. Сохраните билет до конца поездки и сверьте дату, название станции и пункт назначения.";
        String intermediate = "Please confirm: the train leaves at 18:45 from platform 3. In case of a delay, check the station board and ask staff before changing platforms.";
        String warning = "请核对日期、时间和站台信息。";
        activity.applyDebugPreview(source, translated, intermediate, warning);
    }
}
