package local.translator.mvp;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ClipData;
import android.content.ContentValues;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.res.ColorStateList;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.graphics.Typeface;
import android.util.Base64;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.ExifInterface;
import android.media.MediaRecorder;
import android.net.ConnectivityManager;
import android.net.LinkProperties;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.net.Uri;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.text.InputType;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.inputmethod.InputMethodManager;
import android.view.WindowManager;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.Locale;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.Proxy;
import java.nio.charset.StandardCharsets;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;

import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Call;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

/** Two-person, face-to-face translator. Network and audio protocol intentionally match the MVP API. */
public final class MainActivity extends Activity {
    private static final int SAMPLE_RATE = 16000, MAX_BYTES = 2 * 1024 * 1024;
    private static final int MAX_IMAGE_BYTES = 12 * 1024 * 1024;
    private static final int PICK_IMAGE_REQUEST = 42;
    private static final int TAKE_PHOTO_REQUEST = 43;
    private static final String CAMERA_URI_STATE = "pendingCameraUri";
    private static final long MAX_RECORD_MS = 60_000;
    private final ExecutorService worker = Executors.newCachedThreadPool();
    private final ExecutorService healthWorker = Executors.newSingleThreadExecutor();
    private final Handler main = new Handler(Looper.getMainLooper());
    private Spinner languageField;
    private EditText hostField;
    private LinearLayout drawer;
    private LinearLayout conversationRoot;
    private ImageTranslationPage imagePage;
    private Button imageEntry, drawerDone;
    private ScrollView drawerScroll;
    private View scrim;
    private TextView drawerTitle, endpointLabel, languageLabel, networkHint, connectionLabel;
    private Button previewButton;
    private boolean drawerOpen, busy, destroyed;
    private boolean showingImagePage;
    private volatile int imageOperationId;
    private volatile Call imageCall;
    private int imagePickerOperationId;
    private Uri pendingCameraUri;
    private String activeRoute, pendingRoute, resultRoute, pendingSource = "";
    private String activeRequestSource = "";
    private int operationId;
    private String currentSource = "", currentTranslation = "", currentIntermediate = "", currentWarning = "";
    private HistoryTurn previousTurn;
    private PendingTranslationPresentation.Phase pendingPhase = PendingTranslationPresentation.Phase.IDLE;
    private boolean translationStale;
    private boolean qualityReview;
    private boolean hasOperationStatus;
    private boolean pendingTurnActive;
    private int conversationEpoch;
    private Pane russianPane, basePane;
    private TextView connection;
    private volatile boolean recording;
    private AudioRecord recorder;
    private ByteArrayOutputStream pcm;
    private Thread recordThread;
    private long recordingStarted;
    private volatile String recordingError;
    private Pane recordingPane;
    private boolean permissionPending;
    private int selectedLanguagePosition = -1;
    private static final class HistoryTurn {
        final String route, source, translation, intermediate, warning;
        HistoryTurn(String route, String source, String translation, String intermediate, String warning) {
            this.route = route; this.source = source; this.translation = translation; this.intermediate = intermediate; this.warning = warning;
        }
    }
    private final Runnable healthRefresh = new Runnable() {
        @Override public void run() {
            refreshConnection();
            if (!destroyed) main.postDelayed(this, 8000);
        }
    };

    private final class Pane {
        final boolean russian;
        final LinearLayout card, content;
        final TextView heading, state, sourceTitle, source, translationTitle, translation, quality, details, idlePrompt;
        final LinearLayout handoffPanel;
        final LinearLayout sourceActions;
        final TextView handoffMessage;
        final Button handoffContinue, handoffCancel;
        final ScrollView scroll;
        int handoffEpoch;
        final Button record, type, edit, retry, discard, more;
        boolean detailsOpen;
        Pane(boolean russian) {
            this.russian = russian;
            String lang = russian ? "Русский" : (isEnglish() ? "English" : "中文");
            card = new LinearLayout(MainActivity.this); card.setOrientation(LinearLayout.VERTICAL);
            card.setPadding(dp(18), dp(14), dp(18), dp(14)); card.setBackgroundColor(russian ? 0xfff1edff : 0xffedf4ff);
            card.setElevation(dp(2));
            content = new LinearLayout(MainActivity.this); content.setOrientation(LinearLayout.VERTICAL);
            heading = text(lang, 18, true);
            heading.setTextColor(russian ? 0xff514092 : 0xff285c9f);
            state = text(russian ? "Ожидание" : (isEnglish() ? "Ready" : "等待对话"), 13, false);
            sourceTitle = text(russian ? "Исходный текст" : (isEnglish() ? "Original" : "原文"), 12, true);
            source = text(russian ? "Здесь появится распознанная речь" : (isEnglish() ? "Recognized speech appears here" : "识别出的语音会显示在这里"), 17, false);
            source.setMinHeight(dp(42)); source.setTextIsSelectable(true);
            translationTitle = text(russian ? "Перевод для вас" : (isEnglish() ? "Translation for you" : "给你看的译文"), 12, true);
            translation = text(russian ? "Перевод появится здесь" : (isEnglish() ? "Translation appears here" : "译文会显示在这里"), 23, true);
            translation.setMinHeight(dp(58)); translation.setTextIsSelectable(true);
            translation.setTextColor(russian ? 0xff392b75 : 0xff174b86);
            idlePrompt = text("", 25, true); idlePrompt.setGravity(Gravity.CENTER); idlePrompt.setTextColor(russian ? 0xff514092 : 0xff285c9f);
            idlePrompt.setMinHeight(dp(190)); idlePrompt.setPadding(dp(12), dp(12), dp(12), dp(12));
            handoffPanel = new LinearLayout(MainActivity.this); handoffPanel.setOrientation(LinearLayout.VERTICAL);
            handoffPanel.setPadding(dp(16), dp(14), dp(16), dp(14)); handoffPanel.setBackgroundColor(russian ? 0xffded7fa : 0xffdceaff); handoffPanel.setVisibility(View.GONE);
            handoffMessage = text("", 18, true); handoffMessage.setTextColor(0xff33296b); handoffPanel.addView(handoffMessage);
            LinearLayout handoffActions = new LinearLayout(MainActivity.this); handoffActions.setOrientation(LinearLayout.HORIZONTAL);
            handoffContinue = smallButton("Продолжить"); handoffCancel = smallButton("Отмена");
            handoffActions.addView(handoffCancel, new LinearLayout.LayoutParams(0, -2, 1)); handoffActions.addView(handoffContinue, new LinearLayout.LayoutParams(0, -2, 1));
            handoffPanel.addView(handoffActions);
            quality = text("", 13, false); quality.setTextColor(0xff8a4b00); quality.setVisibility(View.GONE);
            edit = smallButton(russian ? "Изменить оригинал" : (isEnglish() ? "Edit original" : "修改原文"));
            retry = smallButton(russian ? "Перевести снова" : (isEnglish() ? "Translate again" : "重新翻译")); retry.setEnabled(false);
            more = smallButton(russian ? "Подробнее" : (isEnglish() ? "Details" : "更多详情"));
            details = text("", 13, false); details.setVisibility(View.GONE);
            sourceActions = new LinearLayout(MainActivity.this); sourceActions.setOrientation(LinearLayout.HORIZONTAL);
            discard = smallButton(russian ? "Отменить" : (isEnglish() ? "Discard" : "丢弃")); discard.setVisibility(View.GONE);
            discard.setBackgroundTintList(ColorStateList.valueOf(russian ? 0xffe6e0ff : 0xffdceaff));
            sourceActions.addView(edit, new LinearLayout.LayoutParams(0, -2, 1)); sourceActions.addView(retry, new LinearLayout.LayoutParams(0, -2, 1)); sourceActions.addView(discard, new LinearLayout.LayoutParams(0, -2, 1));
            record = new Button(MainActivity.this); record.setAllCaps(false); record.setTextSize(17); record.setMinHeight(dp(70));
            record.setBackgroundTintList(ColorStateList.valueOf(russian ? 0xff55459a : 0xff2864ad)); record.setTextColor(0xffffffff);
            record.setContentDescription(recordDescription(russian));
            record.setOnClickListener(v -> {
                if (recorder != null && recordingPane == Pane.this) finishRecording();
                else startRecording(Pane.this);
            });
            type = smallButton(russian ? "⌨ Ввести текст" : (isEnglish() ? "⌨ Type instead" : "⌨ 改用打字"));
            type.setTextSize(14); type.setMinHeight(dp(54)); type.setBackgroundTintList(ColorStateList.valueOf(russian ? 0xffe6e0ff : 0xffdceaff)); type.setTextColor(russian ? 0xff40347e : 0xff244f83);
            edit.setBackgroundTintList(ColorStateList.valueOf(russian ? 0xffe6e0ff : 0xffdceaff)); retry.setBackgroundTintList(ColorStateList.valueOf(russian ? 0xffe6e0ff : 0xffdceaff)); more.setBackgroundTintList(ColorStateList.valueOf(russian ? 0xffe6e0ff : 0xffdceaff));
            content.addView(heading); content.addView(handoffPanel); content.addView(idlePrompt); content.addView(gap(3)); content.addView(sourceTitle); content.addView(source);
            content.addView(sourceActions); content.addView(gap(3)); content.addView(translationTitle); content.addView(translation); content.addView(quality); content.addView(more); content.addView(details);
            LinearLayout actions = new LinearLayout(MainActivity.this); actions.setOrientation(LinearLayout.VERTICAL);
            LinearLayout buttons = new LinearLayout(MainActivity.this); buttons.setOrientation(LinearLayout.HORIZONTAL); buttons.setGravity(Gravity.CENTER_VERTICAL);
            LinearLayout.LayoutParams primaryWidth = new LinearLayout.LayoutParams(0, -2, 3);
            LinearLayout.LayoutParams secondaryWidth = new LinearLayout.LayoutParams(0, -2, 2);
            // Both rows put the primary action at layout-end. The Russian card's 180° rotation
            // mirrors that to screen-left, which is the Russian speaker's visual right side.
            buttons.addView(type, secondaryWidth); buttons.addView(record, primaryWidth);
            actions.addView(state); actions.addView(buttons);
            scroll = new ScrollView(MainActivity.this); scroll.setFillViewport(true);
            // Keep an unobtrusive thumb visible whenever a long conversation card can scroll.
            scroll.setVerticalScrollBarEnabled(true); scroll.setScrollbarFadingEnabled(false);
            scroll.setScrollBarSize(dp(3)); scroll.setScrollBarStyle(View.SCROLLBARS_INSIDE_INSET);
            scroll.addView(content);
            card.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1)); card.addView(actions);
            record.setOnTouchListener((v, e) -> onRecordTouch(this, e));
            type.setOnClickListener(v -> promptTypedText(this));
            edit.setOnClickListener(v -> toggleCorrection(this));
            discard.setOnClickListener(v -> discardPendingTurn(this));
            handoffContinue.setOnClickListener(v -> {
                if (handoffEpoch != conversationEpoch) { clearHandoff(this); return; }
                handoffPanel.setVisibility(View.GONE);
                showTextInput(this, handoffMessage.getTag() instanceof String ? (String)handoffMessage.getTag() : "", Boolean.TRUE.equals(handoffContinue.getTag()));
            });
            handoffCancel.setOnClickListener(v -> clearHandoff(this));
            retry.setOnClickListener(v -> retryTranslation(this));
            more.setOnClickListener(v -> { detailsOpen = !detailsOpen; renderResult(); });
        }
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        FrameLayout frame = new FrameLayout(this);
        LinearLayout root = new LinearLayout(this); conversationRoot = root; root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(10), dp(4), dp(10), dp(6)); root.setBackgroundColor(0xfff3f4f6);
        root.setOnApplyWindowInsetsListener((view, insets) -> {
            view.setPadding(dp(10), dp(4) + insets.getSystemWindowInsetTop(), dp(10), dp(6) + insets.getSystemWindowInsetBottom());
            return insets;
        });
        russianPane = new Pane(true); basePane = new Pane(false);
        russianPane.card.setRotation(180f); // Content faces the Russian conversation partner at the opposite side of the table.
        root.addView(russianPane.card, new LinearLayout.LayoutParams(-1, 0, 1));
        LinearLayout divider = new LinearLayout(this); divider.setGravity(Gravity.CENTER); divider.setMinimumHeight(dp(38));
        TextView dividerLabel = text("↕  Разговор · 对话 · Conversation  ↕", 10, true); dividerLabel.setGravity(Gravity.CENTER); dividerLabel.setTextColor(0xff626a73);
        divider.addView(dividerLabel);
        Button settingsEntry = smallButton("⚙"); settingsEntry.setTextSize(12); settingsEntry.setMinWidth(dp(42)); settingsEntry.setMinHeight(dp(34));
        settingsEntry.setPadding(dp(4), 0, dp(4), 0); settingsEntry.setContentDescription("打开设置 · Open settings · Открыть настройки");
        settingsEntry.setOnClickListener(v -> setDrawerOpen(true)); divider.addView(settingsEntry); root.addView(divider);
        root.addView(basePane.card, new LinearLayout.LayoutParams(-1, 0, 1));
        frame.addView(root, new FrameLayout.LayoutParams(-1, -1));

        imagePage = new ImageTranslationPage(this, new ImageTranslationPage.Listener() {
            @Override public void onTakePhoto() { openCamera(); }
            @Override public void onChooseFromGallery() { openImagePicker(); }
            @Override public void onTranslate(byte[] image, String mimeType, String route) { translateImage(image, mimeType, route); }
            @Override public void onBack() { showConversationPage(); }
        });
        imagePage.setVisibility(View.GONE);
        frame.addView(imagePage, new FrameLayout.LayoutParams(-1, -1));

        // Reserve only the padded left gutter for drawer swipes; the cards' text and controls remain clear.
        View edgeSwipe = new View(this); edgeSwipe.setClickable(true);
        edgeSwipe.setOnTouchListener(new View.OnTouchListener() {
            float startX, startY; boolean opened;
            @Override public boolean onTouch(View v, MotionEvent e) {
                if (e.getActionMasked() == MotionEvent.ACTION_DOWN) { startX = e.getX(); startY = e.getY(); opened = false; return true; }
                if (e.getActionMasked() == MotionEvent.ACTION_MOVE) {
                    float dx = e.getX() - startX, dy = e.getY() - startY;
                    if (!opened && dx > dp(42) && Math.abs(dx) > Math.abs(dy) * 1.4f) { opened = true; setDrawerOpen(true); }
                    return true;
                }
                return true;
            }
        });
        edgeSwipe.setSystemUiVisibility(View.SYSTEM_UI_FLAG_LAYOUT_STABLE);
        edgeSwipe.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) -> {
            if (android.os.Build.VERSION.SDK_INT >= 29) v.setSystemGestureExclusionRects(java.util.Collections.singletonList(new android.graphics.Rect(0, 0, v.getWidth(), v.getHeight())));
        });
        FrameLayout.LayoutParams edgeParams = new FrameLayout.LayoutParams(dp(24), -1, Gravity.LEFT | Gravity.TOP);
        // Begin just inside Android's reserved system-back strip, avoiding a conflict with OS navigation.
        edgeParams.leftMargin = dp(24); frame.addView(edgeSwipe, edgeParams);

        scrim = new View(this); scrim.setBackgroundColor(0x66000000); scrim.setVisibility(View.GONE);
        scrim.setOnClickListener(v -> setDrawerOpen(false)); frame.addView(scrim, new FrameLayout.LayoutParams(-1, -1));
        drawer = new LinearLayout(this); drawer.setOrientation(LinearLayout.VERTICAL); drawer.setBackgroundColor(0xffe9edf3);
        drawer.setOnApplyWindowInsetsListener((view, insets) -> { view.setPadding(dp(16), dp(12) + insets.getSystemWindowInsetTop(), dp(16), dp(16) + insets.getSystemWindowInsetBottom()); return insets; });
        drawerScroll = new ScrollView(this); drawerScroll.setFillViewport(true);
        LinearLayout drawerContent = new LinearLayout(this); drawerContent.setOrientation(LinearLayout.VERTICAL);
        drawerContent.setPadding(dp(16), dp(12), dp(16), dp(16));
        drawerScroll.addView(drawerContent);
        drawer.addView(drawerScroll, new LinearLayout.LayoutParams(-1, -1));
        drawerTitle = text("连接与语言", 18, true); drawerContent.addView(drawerTitle);
        endpointLabel = text("Mac 热点服务地址", 13, false); drawerContent.addView(endpointLabel); hostField = field("10.10.10.1:8766", "10.10.10.1:8766"); drawerContent.addView(hostField);
        languageLabel = text("语言组合", 13, false); drawerContent.addView(languageLabel); languageField = new Spinner(this);
        languageField.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item, new String[]{"中文 ↔ Русский", "English ↔ Русский"}));
        drawerContent.addView(languageField);
        connectionLabel = text("连接状态", 13, true); drawerContent.addView(connectionLabel);
        connection = text("正在检查连接…", 14, true); connection.setPadding(dp(8), dp(6), dp(8), dp(6));
        connection.setBackgroundColor(0xfff7f8fa); drawerContent.addView(connection);
        networkHint = text("请加入 Mac 热点。上传只使用已验证的热点 Wi‑Fi，不会切换到蜂窝网络。", 13, false); networkHint.setPadding(0, dp(10), 0, dp(4)); drawerContent.addView(networkHint);
        imageEntry = smallButton("图片翻译"); imageEntry.setOnClickListener(v -> { setDrawerOpen(false); showImagePage(); }); drawerContent.addView(imageEntry);
        drawerDone = smallButton("完成"); drawerDone.setOnClickListener(v -> { setDrawerOpen(false); updateLanguageUi(); refreshConnection(); }); drawerContent.addView(drawerDone);
        if ((getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) != 0) {
            previewButton = smallButton("预览译文排版");
            previewButton.setOnClickListener(v -> {
                try { Class.forName("local.translator.mvp.DebugPreview").getMethod("show", MainActivity.class).invoke(null, this); }
                catch (Exception ignored) { }
            });
            drawerContent.addView(previewButton);
        }
        languageField.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(android.widget.AdapterView<?> p, View v, int position, long id) { handleLanguageSelection(position); }
            @Override public void onNothingSelected(android.widget.AdapterView<?> p) { }
        });
        selectedLanguagePosition = languageField.getSelectedItemPosition();
        drawer.setVisibility(View.GONE); drawer.setElevation(dp(12));
        FrameLayout.LayoutParams drawerParams = new FrameLayout.LayoutParams(Math.min(dp(330), getResources().getDisplayMetrics().widthPixels - dp(48)), -1, Gravity.LEFT | Gravity.TOP);
        frame.addView(drawer, drawerParams); setContentView(frame);
        if (android.os.Build.VERSION.SDK_INT >= 29) {
            frame.setSystemGestureExclusionRects(java.util.Collections.singletonList(new android.graphics.Rect(0, 0, dp(40), frame.getHeight())));
            frame.addOnLayoutChangeListener((v, l, t, r, b, ol, ot, or, ob) ->
                    v.setSystemGestureExclusionRects(java.util.Collections.singletonList(new android.graphics.Rect(0, 0, dp(40), v.getHeight()))));
        }
        updateLanguageUi(); renderResult(); refreshConnection(); main.postDelayed(healthRefresh, 8000);
        if (state != null) {
            String cameraUri = state.getString(CAMERA_URI_STATE);
            if (cameraUri != null) {
                pendingCameraUri = Uri.parse(cameraUri);
                imagePickerOperationId = imageOperationId;
                showImagePage();
            }
        }
    }

    @Override protected void onSaveInstanceState(Bundle outState) {
        if (pendingCameraUri != null) outState.putString(CAMERA_URI_STATE, pendingCameraUri.toString());
        super.onSaveInstanceState(outState);
    }

    private boolean isEnglish() { return languageField != null && languageField.getSelectedItemPosition() == 1; }
    private String recordDescription(boolean russian) {
        if (russian) return "Удерживайте, чтобы говорить по-русски. TalkBack: нажмите для начала и повторно для отправки.";
        return isEnglish() ? "Press and hold to speak English. With TalkBack, tap to start and tap again to send." : "按住说中文。使用 TalkBack 时，点按开始录音，再点按发送。";
    }
    private void handleLanguageSelection(int position) {
        if (selectedLanguagePosition < 0) { selectedLanguagePosition = position; updateLanguageUi(); return; }
        int previous = selectedLanguagePosition;
        if (previous == position) { updateLanguageUi(); return; }
        selectedLanguagePosition = position;
        updateLanguageUi();
        switchLanguageGroup(previous, position);
    }
    private void switchLanguageGroup(int previousPosition, int newPosition) {
        if (recorder != null) {
            selectedLanguagePosition = previousPosition;
            languageField.setSelection(previousPosition);
            updateLanguageUi();
            setBothState(isEnglish() ? "Finish the current recording before changing languages" : "请先完成当前录音再切换语言", "Завершите запись перед сменой языков");
            return;
        }
        conversationEpoch++;
        clearHandoff(russianPane); clearHandoff(basePane);
        String russian = LanguageSwitch.russianSource(pendingTurnActive, pendingRoute, pendingSource,
                resultRoute, currentSource, currentTranslation);
        if (resultRoute != null && !currentSource.isEmpty() && !currentTranslation.isEmpty()) {
            previousTurn = new HistoryTurn(resultRoute, currentSource, currentTranslation, currentIntermediate, currentWarning);
        }
        if (busy) {
            // Invalidate callbacks from the old pair while allowing its socket call to finish independently.
            operationId++; busy = false;
        }
        pendingTurnActive = false; pendingSource = ""; pendingRoute = null;
        activeRequestSource = "";
        pendingPhase = PendingTranslationPresentation.Phase.IDLE;
        currentSource = ""; currentTranslation = ""; currentIntermediate = ""; currentWarning = "";
        qualityReview = false; translationStale = false; resultRoute = null;
        markBusy(false);
        if (russian == null || russian.trim().isEmpty()) {
            setBothState(isEnglish() ? "No Russian text to translate yet. Enter or record a Russian phrase." : "当前没有可重译的俄文。请先输入或录制俄语。",
                    "Пока нет русского текста для перевода. Введите или запишите фразу по-русски.");
            return;
        }
        beginTranslation(russian, LanguageSwitch.routeForBase(isEnglish() ? "en" : "zh"), false);
    }
    boolean isEnglishForPreview() { return isEnglish(); }
    void applyDebugPreview(String source, String translated, String intermediate, String warning) {
        setDrawerOpen(false);
        currentSource = source; currentTranslation = translated;
        currentIntermediate = intermediate;
        currentWarning = warning; qualityReview = true; translationStale = false;
        pendingTurnActive = false; pendingSource = ""; resultRoute = baseLanguage() + "-ru";
        russianPane.state.setText("Перевод готов · пример"); basePane.state.setText(isEnglish() ? "Translation ready · preview" : "翻译完成 · 预览");
        renderResult();
    }
    private String baseLanguage() { return isEnglish() ? "en" : "zh"; }
    private void updateLanguageUi() {
        if (basePane == null) return;
        String lower = isEnglish() ? "English" : "中文";
        basePane.heading.setText(lower); basePane.sourceTitle.setText(isEnglish() ? "Original" : "原文");
        basePane.translationTitle.setText(isEnglish() ? "Translation" : "译文");
        basePane.record.setText(isEnglish() ? "Hold to speak" : "按住说话");
        basePane.record.setContentDescription(recordDescription(false));
        basePane.type.setText(isEnglish() ? "⌨ Type" : "⌨ 打字");
        basePane.edit.setText(isEnglish() ? "Edit original" : "修改原文"); basePane.retry.setText(isEnglish() ? "Translate again" : "重新翻译");
        basePane.discard.setText(isEnglish() ? "Discard" : "丢弃");
        basePane.idlePrompt.setText(isEnglish() ? "Your turn\nHold to speak" : "轮到你说话\n按住按钮开始");
        russianPane.idlePrompt.setText("Ваша очередь\nНажмите и удерживайте");
        drawerTitle.setText(isEnglish() ? "Connection and language" : "连接与语言");
        connectionLabel.setText(isEnglish() ? "Hotspot and service status" : "热点与服务状态");
        endpointLabel.setText(isEnglish() ? "Mac hotspot service address" : "Mac 热点服务地址");
        languageLabel.setText(isEnglish() ? "Language pair" : "语言组合");
        networkHint.setText(isEnglish() ? "Join the Mac hotspot. Uploads use only its verified Wi‑Fi and never fall back to cellular." : "请加入 Mac 热点。上传只使用已验证的热点 Wi‑Fi，不会切换到蜂窝网络。");
        drawerDone.setText(isEnglish() ? "Done" : "完成");
        if (previewButton != null) previewButton.setText(isEnglish() ? "Preview translated layout" : "预览译文排版");
        russianPane.record.setText("Удерживайте, чтобы говорить"); russianPane.type.setText("⌨ Ввести текст");
        russianPane.translationTitle.setText("Перевод");
        russianPane.edit.setText("Изменить оригинал"); russianPane.retry.setText("Перевести снова");
        russianPane.discard.setText("Отменить");
        imageEntry.setText(isEnglish() ? "Image translation" : "图片翻译");
        String previousImageRoute = imagePage.getRoute();
        imagePage.setLanguage(isEnglish());
        if (!previousImageRoute.equals(imagePage.getRoute())) cancelImageRequest();
        if (!hasOperationStatus && !busy && recorder == null && !pendingTurnActive) { basePane.state.setText(isEnglish() ? "Ready to talk" : "等待对话"); russianPane.state.setText("Можно говорить"); }
        renderResult();
    }

    private void showImagePage() {
        if (drawerOpen) setDrawerOpen(false);
        showingImagePage = true;
        conversationRoot.setVisibility(View.GONE);
        imagePage.setVisibility(View.VISIBLE);
        imagePage.translateStaleImage();
    }

    private void showConversationPage() {
        if (imagePage.isBusy()) {
            cancelImageRequest();
            imagePage.setCancelled();
        }
        showingImagePage = false;
        imagePage.setVisibility(View.GONE);
        conversationRoot.setVisibility(View.VISIBLE);
    }

    private void cancelImageRequest() {
        imageOperationId++;
        Call call = imageCall;
        imageCall = null;
        if (call != null) call.cancel();
    }

    private void openImagePicker() {
        if (imagePage.isBusy()) cancelImageRequest();
        imagePickerOperationId = ++imageOperationId;
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("image/*");
        try { startActivityForResult(intent, PICK_IMAGE_REQUEST); }
        catch (Exception ex) { imagePage.setFailure("无法打开系统图片选择器"); }
    }

    private void openCamera() {
        if (imagePage.isBusy()) cancelImageRequest();
        imagePickerOperationId = ++imageOperationId;
        ContentValues values = new ContentValues();
        values.put(MediaStore.Images.Media.DISPLAY_NAME, "translator_" + System.currentTimeMillis() + ".jpg");
        values.put(MediaStore.Images.Media.MIME_TYPE, "image/jpeg");
        values.put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/Translator");
        try {
            pendingCameraUri = getContentResolver().insert(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values);
            if (pendingCameraUri == null) throw new IOException("无法创建照片");
            Intent intent = new Intent(MediaStore.ACTION_IMAGE_CAPTURE);
            intent.putExtra(MediaStore.EXTRA_OUTPUT, pendingCameraUri);
            intent.setClipData(ClipData.newRawUri("photo", pendingCameraUri));
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
            startActivityForResult(intent, TAKE_PHOTO_REQUEST);
        } catch (Exception ex) {
            discardPendingCameraPhoto();
            imagePage.setFailure("无法打开相机或创建照片");
        }
    }

    private void discardPendingCameraPhoto() {
        Uri uri = pendingCameraUri;
        pendingCameraUri = null;
        if (uri != null) {
            try { getContentResolver().delete(uri, null, null); }
            catch (Exception ignored) { }
        }
    }

    @Override protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode != PICK_IMAGE_REQUEST && requestCode != TAKE_PHOTO_REQUEST) return;
        boolean captured = requestCode == TAKE_PHOTO_REQUEST;
        Uri returnedUri = data == null ? null : data.getData();
        Uri uri = captured && pendingCameraUri != null ? pendingCameraUri : returnedUri;
        if (!showingImagePage || imagePickerOperationId != imageOperationId) {
            if (captured) discardPendingCameraPhoto();
            return;
        }
        if (resultCode != RESULT_OK) {
            if (captured) discardPendingCameraPhoto();
            if (captured) imagePage.setFailure("相机未完成拍摄");
            return; // Picker cancellation is expected; camera cancellation is shown above.
        }
        if (uri == null) {
            if (captured) discardPendingCameraPhoto();
            imagePage.setFailure(captured ? "相机没有返回照片" : "未选择图片");
            return;
        }
        final int id = ++imageOperationId;
        imagePage.setReading();
        worker.execute(() -> {
            try {
                String mime = acceptedImageMime(getContentResolver().getType(uri), uri);
                if (mime == null) throw new IOException("仅支持 JPEG、PNG、HEIC、HEIF 或 WebP 图片");
                byte[] bytes;
                try (InputStream input = getContentResolver().openInputStream(uri)) {
                    if (input == null) throw new IOException("无法读取所选图片");
                    bytes = readLimited(input, MAX_IMAGE_BYTES);
                }
                Bitmap bitmap = decodePreview(bytes);
                if (bitmap == null) throw new IOException("无法预览所选图片格式");
                main.post(() -> {
                    if (captured) {
                        if (uri.equals(pendingCameraUri)) pendingCameraUri = null;
                        else discardPendingCameraPhoto();
                    }
                    if (!destroyed && id == imageOperationId) imagePage.setSelectedImage(bytes, mime, bitmap);
                });
            } catch (Exception ex) {
                main.post(() -> {
                    if (captured) discardPendingCameraPhoto();
                    if (!destroyed && id == imageOperationId) imagePage.setFailure(message(ex));
                });
            }
        });
    }

    private String acceptedImageMime(String supplied, Uri uri) {
        String mime = supplied == null ? "" : supplied.toLowerCase(Locale.ROOT).trim();
        if ("image/jpg".equals(mime)) mime = "image/jpeg";
        if ("image/jpeg".equals(mime) || "image/png".equals(mime) || "image/heic".equals(mime) ||
                "image/heif".equals(mime) || "image/webp".equals(mime)) return mime;
        String name = "";
        try (Cursor cursor = getContentResolver().query(uri, new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (cursor != null && cursor.moveToFirst()) name = cursor.getString(0);
        } catch (Exception ignored) { }
        if (name != null) {
            String lower = name.toLowerCase(Locale.ROOT);
            if (lower.endsWith(".jpg") || lower.endsWith(".jpeg")) return "image/jpeg";
            if (lower.endsWith(".png")) return "image/png";
            if (lower.endsWith(".heic")) return "image/heic";
            if (lower.endsWith(".heif")) return "image/heif";
            if (lower.endsWith(".webp")) return "image/webp";
        }
        return null;
    }

    private byte[] readLimited(InputStream input, int limit) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream(Math.min(limit, 64 * 1024));
        byte[] buffer = new byte[32 * 1024];
        int total = 0, count;
        while ((count = input.read(buffer)) != -1) {
            total += count;
            if (total > limit) throw new IOException("图片超过 12 MiB 限制");
            output.write(buffer, 0, count);
        }
        if (total == 0) throw new IOException("所选图片为空");
        return output.toByteArray();
    }

    private Bitmap decodePreview(byte[] bytes) {
        BitmapFactory.Options bounds = new BitmapFactory.Options(); bounds.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(bytes, 0, bytes.length, bounds);
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null;
        int sample = 1;
        while (bounds.outWidth / sample > 1440 || bounds.outHeight / sample > 1440) sample *= 2;
        BitmapFactory.Options options = new BitmapFactory.Options(); options.inSampleSize = sample;
        options.inPreferredConfig = Bitmap.Config.RGB_565;
        Bitmap bitmap = BitmapFactory.decodeByteArray(bytes, 0, bytes.length, options);
        if (bitmap == null) return null;
        try {
            ExifInterface exif = new ExifInterface(new ByteArrayInputStream(bytes));
            int orientation = exif.getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL);
            int degrees = orientation == ExifInterface.ORIENTATION_ROTATE_90 ? 90
                    : orientation == ExifInterface.ORIENTATION_ROTATE_180 ? 180
                    : orientation == ExifInterface.ORIENTATION_ROTATE_270 ? 270 : 0;
            if (degrees != 0) {
                Matrix rotation = new Matrix();
                rotation.postRotate(degrees);
                Bitmap upright = Bitmap.createBitmap(bitmap, 0, 0, bitmap.getWidth(), bitmap.getHeight(), rotation, true);
                if (upright != bitmap) bitmap.recycle();
                bitmap = upright;
            }
        } catch (IOException ignored) { }
        return bitmap;
    }

    private void translateImage(byte[] image, String mime, String route) {
        if (image == null || image.length == 0 || image.length > MAX_IMAGE_BYTES) {
            imagePage.setFailure("图片必须小于或等于 12 MiB"); return;
        }
        if (!"ru-zh".equals(route) && !"ru-en".equals(route)) {
            imagePage.setFailure("图片翻译仅支持俄文→中文或俄文→英文"); return;
        }
        String host = hostField.getText().toString().trim();
        Network wifi = findWifiNetwork();
        if (wifi == null || !isAllowedEndpoint(host)) {
            imagePage.setFailure("请连接已验证的 Mac 热点 Wi‑Fi"); refreshConnection(); return;
        }
        final int id = ++imageOperationId;
        imagePage.setLoading();
        worker.execute(() -> {
            try {
                String imageHost = host.substring(0, host.lastIndexOf(':')) + ":8767";
                OkHttpClient client = clientFor(wifi).newBuilder()
                        .readTimeout(16, TimeUnit.MINUTES).writeTimeout(60, TimeUnit.SECONDS)
                        .callTimeout(17, TimeUnit.MINUTES).build();
                Request request = new Request.Builder().url("http://" + imageHost + "/image")
                        .header("X-Request-ID", UUID.randomUUID().toString())
                        .header("X-Translation-Route", route)
                        .post(RequestBody.create(image, MediaType.get(mime))).build();
                Call call = client.newCall(request);
                imageCall = call;
                if (destroyed || id != imageOperationId) { call.cancel(); return; }
                String responseJson;
                try (Response response = call.execute()) {
                    if (response.body() == null) throw new IOException("Mac 图片服务没有返回结果");
                    responseJson = response.body().string();
                    if (!response.isSuccessful()) throw new IOException(imageHttpError(response.code(), responseJson));
                } finally {
                    if (imageCall == call) imageCall = null;
                }
                JSONObject body = new JSONObject(responseJson);
                String encoded = body.optString("rendered_image_base64", "");
                if (encoded.isEmpty()) throw new IOException("响应缺少重绘图片");
                byte[] renderedBytes = Base64.decode(encoded, Base64.DEFAULT);
                Bitmap rendered = decodePreview(renderedBytes);
                if (rendered == null) throw new IOException("无法解码 Mac 返回的译文图片");
                String[] text = imageText(body);
                main.post(() -> { if (!destroyed && id == imageOperationId) imagePage.setResult(rendered, text[0], text[1], text[2], route); });
            } catch (Exception ex) {
                main.post(() -> { if (!destroyed && id == imageOperationId) imagePage.setFailure(message(ex)); });
            }
        });
    }

    private String[] imageText(JSONObject body) {
        StringBuilder source = new StringBuilder(), translation = new StringBuilder(), warnings = new StringBuilder();
        org.json.JSONArray rows = body.optJSONArray("rows");
        if (rows == null) rows = body.optJSONArray("regions");
        if (rows != null) {
            for (int i = 0; i < rows.length(); i++) {
                JSONObject row = rows.optJSONObject(i); if (row == null) continue;
                String original = row.optString("source_text", row.optString("text", "")).trim();
                String translated = row.optString("translation", row.optString("translated_text", "")).trim();
                String price = row.optString("price", "").trim(), time = row.optString("time", "").trim();
                if (!price.isEmpty() || !time.isEmpty()) original += (original.isEmpty() ? "" : "  ·  ") + price + (price.isEmpty() || time.isEmpty() ? "" : "  ·  ") + time;
                if (!original.isEmpty()) appendLine(source, original);
                if (!translated.isEmpty()) appendLine(translation, translated);
                String warning = row.optString("quality_warning", "").trim();
                if (row.optBoolean("review_required", false) && warning.isEmpty()) warning = "请核对这行 OCR 与译文。";
                if (!warning.isEmpty()) appendLine(warnings, warning);
            }
        }
        if (source.length() == 0) {
            org.json.JSONArray boxes = body.optJSONArray("ocr_boxes");
            if (boxes == null) boxes = body.optJSONArray("regions");
            if (boxes != null) for (int i = 0; i < boxes.length(); i++) {
                JSONObject item = boxes.optJSONObject(i); if (item != null) appendLine(source, item.optString("text", item.optString("source_text", "")).trim());
            }
        }
        String warning = body.optString("quality_warning", "").trim();
        if (!warning.isEmpty()) appendLine(warnings, warning);
        return new String[]{source.toString(), translation.toString(), warnings.toString()};
    }

    private String imageHttpError(int code, String responseJson) {
        String error = "";
        try { error = new JSONObject(responseJson).optString("error", ""); } catch (Exception ignored) { }
        if (code == 413 || error.contains("image_size")) return "图片超过 Mac 服务的 12 MiB 限制";
        if (code == 415 || error.contains("expected_jpeg")) return "图片格式不受支持，请选择 JPEG、PNG、HEIC、HEIF 或 WebP";
        if (code == 503 || error.contains("local_inference_failed")) return "Mac 图片服务暂不可用或本地推理失败";
        if (code == 411) return "Mac 图片服务未收到图片长度";
        return "Mac 图片服务返回 HTTP " + code + (error.isEmpty() ? "" : "（" + error + "）");
    }

    private void appendLine(StringBuilder builder, String value) {
        if (value == null || value.isEmpty()) return;
        if (builder.length() > 0) builder.append('\n');
        builder.append(value);
    }

    private void refreshConnection() {
        if (destroyed || connection == null) return;
        String host = hostField.getText().toString().trim(); Network wifi = findWifiNetwork();
        if (wifi == null || !isAllowedEndpoint(host)) {
            connection.setText(isEnglish() ? "● Mac hotspot Wi‑Fi unavailable" : "● Mac 热点 Wi‑Fi 不可用"); connection.setTextColor(0xffa32d24); return;
        }
        connection.setText(isEnglish() ? "● Hotspot Wi‑Fi found · checking Mac service…" : "● 已发现热点 Wi‑Fi · 正在检查 Mac 服务…"); connection.setTextColor(0xff8a5b00);
        healthWorker.execute(() -> {
            boolean available = false;
            try {
                Request request = new Request.Builder().url("http://" + host + "/health").get().build();
                try (Response response = clientFor(wifi).newCall(request).execute()) { available = response.isSuccessful(); }
            } catch (Exception ignored) { }
            boolean ok = available;
            main.post(() -> {
                if (destroyed || connection == null || findWifiNetwork() == null) return;
                if (ok) { connection.setText(isEnglish() ? "● Connected · Mac translation service ready" : "● 已连接 · Mac 翻译服务就绪"); connection.setTextColor(0xff207348); }
                else { connection.setText(isEnglish() ? "● Hotspot found · Mac service unavailable" : "● 热点已连接 · Mac 服务不可用"); connection.setTextColor(0xffa32d24); }
            });
        });
    }

    private boolean onRecordTouch(Pane pane, MotionEvent e) {
        if (e.getAction() == MotionEvent.ACTION_DOWN) { startRecording(pane); return true; }
        if (e.getAction() == MotionEvent.ACTION_UP) { finishRecording(); return true; }
        if (e.getAction() == MotionEvent.ACTION_CANCEL) { cancelRecording(); return true; }
        return true;
    }
    private void startRecording(Pane pane) {
        if (busy || recorder != null) return;
        if (pendingTurnActive) { setBothState(isEnglish() ? "Translate or edit the recognized speech first" : "请先翻译或修改已识别的语音", "Сначала переведите или исправьте распознанную речь"); return; }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            permissionPending = true; requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 1); return;
        }
        Network wifi = findWifiNetwork(); String host = hostField.getText().toString().trim();
        if (wifi == null || !isAllowedEndpoint(host)) { setBothState(isEnglish() ? "Join the Mac hotspot to continue" : "请先连接 Mac 热点", "Подключитесь к точке доступа Mac"); refreshConnection(); return; }
        int min = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
        if (min <= 0) { setBothState(isEnglish() ? "Audio recording is unavailable" : "设备无法启动录音", "Не удалось запустить запись"); return; }
        try {
            activeRoute = pane.russian ? "ru-" + baseLanguage() : baseLanguage() + "-ru"; recordingPane = pane;
            recorder = new AudioRecord(MediaRecorder.AudioSource.MIC, SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, Math.max(min, 6400));
            if (recorder.getState() != AudioRecord.STATE_INITIALIZED) throw new IllegalStateException("录音初始化失败");
            pcm = new ByteArrayOutputStream(); recording = true; recordingStarted = System.currentTimeMillis(); recordingError = null;
            recorder.startRecording(); setBothState(pane == basePane ? (isEnglish() ? "Recording… release to send" : "正在录音… 松开发送") : (isEnglish() ? "Your partner is speaking Russian…" : "对方正在说俄语…"), pane == russianPane ? "Запись… отпустите, чтобы отправить" : "Собеседник говорит…");
            recordThread = new Thread(() -> {
                byte[] buffer = new byte[3200];
                try {
                    while (recording && System.currentTimeMillis() - recordingStarted < MAX_RECORD_MS) {
                        int n = recorder.read(buffer, 0, buffer.length);
                        if (n > 0) synchronized (pcm) { if (pcm.size() + n > MAX_BYTES) { recording = false; break; } pcm.write(buffer, 0, n); }
                        else if (n < 0) { recordingError = "麦克风读取失败 (" + n + ")"; recording = false; break; }
                    }
                } catch (RuntimeException ex) { recordingError = "麦克风读取失败：" + message(ex); recording = false; }
            }, "pcm-capture"); recordThread.start();
        } catch (Exception ex) { releaseRecorder(); setBothState(isEnglish() ? "Recording failed. Try again." : "录音错误，请重试", "Ошибка записи. Попробуйте ещё раз."); }
    }
    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] grants) {
        super.onRequestPermissionsResult(code, permissions, grants);
        if (code == 1 && permissionPending) {
            permissionPending = false; boolean granted = grants.length > 0 && grants[0] == PackageManager.PERMISSION_GRANTED;
            setBothState(granted ? (isEnglish() ? "Hold the speech button again to record" : "请再次按住语音按钮开始录音") : (isEnglish() ? "Microphone permission denied; use typing or allow it in Settings" : "未授予麦克风权限，可改用打字或在设置中允许"),
                    granted ? "Разрешение получено. Удерживайте кнопку, чтобы говорить" : "Нет доступа к микрофону. Разрешите запись или введите текст.");
        }
    }
    private void finishRecording() {
        if (recorder == null) return;
        recording = false; try { if (recordThread != null) recordThread.join(1000); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        byte[] audio; synchronized (pcm) { audio = pcm.toByteArray(); }
        releaseRecorder();
        if (recordingError != null) { setBothState(isEnglish() ? "Microphone recording failed. Try again." : "麦克风读取失败，请重试", "Не удалось записать звук. Попробуйте ещё раз."); return; }
        if (audio.length < 3200) { setBothState(isEnglish() ? "Recording was too short. Try again." : "录音太短，请重试", "Слишком короткая запись. Попробуйте ещё раз"); return; }
        if (audio.length >= MAX_BYTES) { setBothState(isEnglish() ? "Recording is too long. Please shorten it." : "录音过长，请缩短后重试", "Запись слишком длинная. Попробуйте ещё раз"); return; }
        beginAudio(audio, activeRoute);
    }
    private void cancelRecording() {
        if (recorder == null) return; recording = false;
        try { if (recordThread != null) recordThread.join(1000); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        releaseRecorder(); setBothState(isEnglish() ? "Recording canceled" : "录音已取消", "Запись отменена");
    }
    private void releaseRecorder() { recording = false; if (recorder != null) { try { recorder.stop(); } catch (RuntimeException ignored) { } recorder.release(); recorder = null; } }

    private void promptTypedText(Pane pane) {
        if (pendingTurnActive) { setBothState(isEnglish() ? "Translate or edit the recognized speech first" : "请先翻译或修改已识别的语音", "Сначала переведите или исправьте распознанную речь"); return; }
        if (pane.russian) {
            showRussianHandoff(pane, "Поверните телефон экраном к себе, затем введите фразу. Кнопка голосового перевода остаётся на месте.", "", false);
        } else showTextInput(pane, "", false);
    }
    private void showTextInput(Pane pane, String initial, boolean correction) {
        final int dialogEpoch = conversationEpoch;
        EditText input = new EditText(this); input.setMinLines(2); input.setGravity(Gravity.TOP);
        input.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        input.setText(initial); input.setSelection(input.length());
        input.setHint(pane.russian ? "Введите фразу по-русски" : (isEnglish() ? "Type a phrase in English" : "输入要翻译的中文"));
        String title = correction ? (pane.russian ? "Исправить оригинал" : (isEnglish() ? "Edit original" : "修改原文")) : (pane.russian ? "Ввести текст" : (isEnglish() ? "Type a phrase" : "输入要翻译的内容"));
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle(title).setView(input)
                .setNegativeButton(pane.russian ? "Отмена" : (isEnglish() ? "Cancel" : "取消"), null)
                .setPositiveButton(pane.russian ? "Сохранить" : (isEnglish() ? (correction ? "Save" : "Translate") : (correction ? "保存" : "翻译")), (d, w) -> {
                    if (dialogEpoch != conversationEpoch) return;
                    String edited = input.getText().toString().trim();
                    if (correction) acceptCorrection(pane, edited); else beginTyped(edited, pane);
                }).create();
        dialog.setOnShowListener(d -> { input.requestFocus(); input.postDelayed(() -> ((InputMethodManager)getSystemService(Context.INPUT_METHOD_SERVICE)).showSoftInput(input, InputMethodManager.SHOW_IMPLICIT), 180); }); dialog.show();
    }
    private void acceptCorrection(Pane pane, String edited) {
        boolean pending = pendingTurnActive && isPendingSpeaker(pane);
        if (edited.isEmpty()) return;
        if (pending) { pendingSource = edited; }
        else if (resultRoute != null && pane.russian == resultRoute.startsWith("ru-")) {
            currentSource = edited; translationStale = !currentTranslation.isEmpty();
        }
        renderResult();
    }
    private void beginTyped(String source, Pane pane) {
        if (source.isEmpty()) { setBothState(isEnglish() ? "Enter some text first" : "请输入内容", "Введите текст"); return; }
        String route = pane.russian ? "ru-" + baseLanguage() : baseLanguage() + "-ru"; beginTranslation(source, route, false);
    }
    private void toggleCorrection(Pane pane) {
        boolean pending = pendingTurnActive && isPendingSpeaker(pane);
        String source = pending ? pendingSource : currentSource;
        if ((source.isEmpty() && !pending) || (busy && !pending)) return;
        if (pane.russian) {
            showRussianHandoff(pane, "Поверните телефон экраном к себе, чтобы прочитать и исправить оригинал.", source, true);
        } else showTextInput(pane, source, true);
    }
    private void showRussianHandoff(Pane pane, String message, String initial, boolean correction) {
        pane.handoffEpoch = conversationEpoch; pane.handoffMessage.setText(message); pane.handoffMessage.setTag(initial); pane.handoffContinue.setTag(correction);
        pane.handoffContinue.setText("Продолжить"); pane.handoffCancel.setText("Отмена");
        pane.handoffPanel.setVisibility(View.VISIBLE); pane.scroll.post(() -> pane.scroll.smoothScrollTo(0, 0));
    }
    private void clearHandoff(Pane pane) {
        pane.handoffPanel.setVisibility(View.GONE); pane.handoffMessage.setText(""); pane.handoffMessage.setTag(null); pane.handoffContinue.setTag(null);
    }
    private void retryTranslation(Pane pane) {
        if (busy) return;
        boolean pending = pendingTurnActive && isPendingSpeaker(pane);
        String edited = pending ? pendingSource : currentSource;
        String route = pending ? pendingRoute : resultRoute;
        if (edited.isEmpty() || route == null) return;
        if (pending) { pendingSource = edited; beginTranslation(edited, route, true); }
        else { currentSource = edited; translationStale = true; renderResult(); beginTranslation(edited, route, true); }
    }
    private void discardPendingTurn(Pane pane) {
        if (!pendingTurnActive || !isPendingSpeaker(pane)) return;
        operationId++; busy = false; pendingTurnActive = false; pendingSource = ""; pendingRoute = null;
        activeRequestSource = ""; pendingPhase = PendingTranslationPresentation.Phase.IDLE;
        setBothState(isEnglish() ? "Phrase discarded" : "已丢弃当前内容", "Фраза отменена");
        markBusy(false); renderResult();
    }

    private void beginAudio(byte[] audio, String route) {
        String host = hostField.getText().toString().trim(); Network wifi = findWifiNetwork();
        if (!isAllowedEndpoint(host) || wifi == null) { setBothState(isEnglish() ? "Mac hotspot unavailable" : "无法连接 Mac 热点", "Точка доступа Mac недоступна"); refreshConnection(); return; }
        final int id = startOperation(route); pendingRoute = route; pendingSource = ""; pendingTurnActive = false; pendingPhase = PendingTranslationPresentation.Phase.ACTIVE; markBusy(true);
        activeRequestSource = "";
        setBothState(isEnglish() ? "Listening…" : "正在识别语音…", "Распознавание речи…");
        worker.execute(() -> {
            try {
                OkHttpClient client = clientFor(wifi);
                JSONObject recognized = postJson(client, "http://" + host + "/recognize", audio, "audio/L16; rate=16000; channels=1", route);
                String source = recognized.optString("source_text", "").trim();
                if (source.isEmpty()) throw new IOException("没有识别出文字");
                main.post(() -> { if (id == operationId && !destroyed) { pendingSource = source; activeRequestSource = source; pendingTurnActive = true; pendingPhase = PendingTranslationPresentation.Phase.ACTIVE; renderResult(); setBothState(isEnglish() ? "Speech recognized · translating…" : "已识别原文 · 正在翻译…", "Речь распознана · перевод…"); } });
                try {
                    JSONObject translated = postJson(client, "http://" + host + "/translate", new JSONObject().put("source_text", source).toString().getBytes(StandardCharsets.UTF_8), "application/json; charset=utf-8", route);
                    applyTranslation(translated, source, route, id);
                } catch (Exception ex) { failOperation(id, ex, false); }
            } catch (Exception ex) { failOperation(id, ex, true); }
            finally { finishOperation(id); }
        });
    }
    private void beginTranslation(String source, String route, boolean corrected) {
        if (busy) return;
        if (source == null || source.trim().isEmpty()) { setBothState(isEnglish() ? "Enter a phrase first" : "请先输入内容", "Сначала введите фразу"); return; }
        final int id = startOperation(route); pendingRoute = route; pendingSource = source.trim(); activeRequestSource = pendingSource; pendingTurnActive = true;
        pendingPhase = PendingTranslationPresentation.Phase.ACTIVE; renderResult();
        String host = hostField.getText().toString().trim(); Network wifi = findWifiNetwork();
        if (!isAllowedEndpoint(host) || wifi == null) { pendingPhase = PendingTranslationPresentation.Phase.WAITING_NETWORK; markBusy(false); setBothState(isEnglish() ? "Mac hotspot unavailable. Russian text is saved; retry when connected." : "Mac 热点不可用，俄文已保留；连接后可重新翻译。", "Точка доступа Mac недоступна. Русский текст сохранён; повторите перевод после подключения."); renderResult(); refreshConnection(); return; }
        markBusy(true);
        setBothState(isEnglish() ? "Translating…" : "正在翻译…", "Перевод…");
        worker.execute(() -> {
            try {
                JSONObject body = postJson(clientFor(wifi), "http://" + host + "/translate", new JSONObject().put("source_text", source).toString().getBytes(StandardCharsets.UTF_8), "application/json; charset=utf-8", route);
                applyTranslation(body, source, route, id);
            } catch (Exception ex) { failOperation(id, ex, false); }
            finally { finishOperation(id); }
        });
    }
    private int startOperation(String route) { operationId++; return operationId; }
    private void applyTranslation(JSONObject body, String source, String route, int id) {
        main.post(() -> {
            if (destroyed || id != operationId || !pendingSource.trim().equals(source.trim())) return;
            resultRoute = route;
            currentSource = source; currentTranslation = body.optString("text", ""); currentIntermediate = body.optString("intermediate_text", "");
            qualityReview = "review".equals(body.optString("quality_status", "ok"));
            currentWarning = qualityReview ? body.optString("quality_warning", "") : "";
            translationStale = false; pendingTurnActive = false; pendingSource = "";
            activeRequestSource = "";
            pendingPhase = PendingTranslationPresentation.Phase.IDLE; previousTurn = null;
            renderResult();
            String done = (isEnglish() ? "Translation ready" : "翻译完成") + " · " + body.optLong("inference_ms", 0) + " ms";
            setBothState(done, "Перевод готов · " + body.optLong("inference_ms", 0) + " мс");
        });
    }
    private void failOperation(int id, Exception ex, boolean recognition) {
        main.post(() -> { if (destroyed || id != operationId) return;
            String en = recognition ? "Recognition failed. Try again." : "Translation failed. Try again.";
            String zh = recognition ? "识别失败，请重试" : "翻译失败，请重试";
            String ru = recognition ? "Не удалось распознать речь. Попробуйте ещё раз." : "Не удалось перевести. Попробуйте ещё раз.";
            if (pendingTurnActive && !recognition) pendingPhase = PendingTranslationPresentation.Phase.FAILED;
            setBothState(isEnglish() ? en : zh, ru);
            renderResult();
        });
    }
    private void finishOperation(int id) { main.post(() -> { if (id == operationId && !destroyed) {
        if (pendingTurnActive && !activeRequestSource.isEmpty() && !activeRequestSource.equals(pendingSource)) {
            pendingPhase = PendingTranslationPresentation.Phase.FAILED;
            setBothState(isEnglish() ? "Text changed during translation · retry with the edited text" : "文本已修改 · 请重新翻译", "Текст изменён · повторите перевод");
        }
        markBusy(false); renderResult();
    } }); }
    private void markBusy(boolean value) {
        busy = value;
        for (Pane p : new Pane[]{russianPane, basePane}) { p.record.setEnabled(!value && !pendingTurnActive); p.type.setEnabled(!value && !pendingTurnActive); p.edit.setEnabled(!value || (pendingTurnActive && isPendingSpeaker(p))); }
        renderResult();
    }
    private void renderResult() {
        if (russianPane == null) return;
        String emptyRu = "Распознанная речь появится здесь", emptyBase = isEnglish() ? "Recognized speech appears here" : "识别出的语音会显示在这里";
        russianPane.source.setText(currentSource.isEmpty() ? emptyRu : currentSource); basePane.source.setText(currentSource.isEmpty() ? emptyBase : currentSource);
        String waitingRu = currentSource.isEmpty() ? "Перевод появится здесь" : "Перевод выполняется…";
        String waitingBase = isEnglish() ? (currentSource.isEmpty() ? "Translation appears here" : "Translation in progress…") : (currentSource.isEmpty() ? "译文会显示在这里" : "正在翻译…");
        String translation = currentTranslation.isEmpty() || translationStale ? (translationStale && !currentTranslation.isEmpty() ? currentTranslation : waitingRu) : currentTranslation;
        String baseTranslation = currentTranslation.isEmpty() || translationStale ? (translationStale && !currentTranslation.isEmpty() ? currentTranslation : waitingBase) : currentTranslation;
        boolean russianPending = pendingTurnActive && isPendingSpeaker(russianPane);
        boolean basePending = pendingTurnActive && isPendingSpeaker(basePane);
        boolean russianIsSpeaker = pendingTurnActive ? russianPending : (resultRoute != null && resultRoute.startsWith("ru-"));
        boolean baseIsSpeaker = pendingTurnActive ? basePending : (resultRoute != null && !resultRoute.startsWith("ru-"));
        boolean russianIsReceiver = pendingTurnActive ? !russianPending : (!russianIsSpeaker && resultRoute != null);
        boolean baseIsReceiver = pendingTurnActive ? !basePending : (!baseIsSpeaker && resultRoute != null);
        russianPane.translation.setText(pendingTurnActive && russianIsReceiver ? pendingReceiverText(true) : translation);
        basePane.translation.setText(pendingTurnActive && baseIsReceiver ? pendingReceiverText(false) : baseTranslation);
        russianPane.translationTitle.setText(russianIsReceiver ? "Перевод для вас" : "Перевод собеседнику");
        basePane.translationTitle.setText(baseIsReceiver ? (isEnglish() ? "Translation for you" : "给你看的译文") : (isEnglish() ? "Translation for your partner" : "给对方的译文"));
        russianPane.translation.setTextSize(russianIsReceiver ? 25 : 18);
        basePane.translation.setTextSize(baseIsReceiver ? 25 : 18);
        configurePaneContent(russianPane, russianIsSpeaker, russianIsReceiver, russianPending);
        configurePaneContent(basePane, baseIsSpeaker, baseIsReceiver, basePending);
        russianPane.idlePrompt.setVisibility(resultRoute == null && !pendingTurnActive ? View.VISIBLE : View.GONE);
        basePane.idlePrompt.setVisibility(resultRoute == null && !pendingTurnActive ? View.VISIBLE : View.GONE);
        if (conversationRoot != null) {
            float ruWeight = 1f, baseWeight = 1f;
            if (pendingTurnActive || resultRoute != null) {
                boolean ruSpeaker = pendingTurnActive ? russianPending : russianIsSpeaker;
                ruWeight = ruSpeaker ? .4f : .6f; baseWeight = ruSpeaker ? .6f : .4f;
            }
            setPaneWeight(russianPane, ruWeight); setPaneWeight(basePane, baseWeight);
        }
        String warning = currentWarning;
        boolean showWarning = !pendingTurnActive && (qualityReview || !warning.isEmpty() || (translationStale && !currentTranslation.isEmpty()));
        russianPane.quality.setText(showWarning ? "⚠ " + localizedWarning(warning, true) + (translationStale ? " Перевод может быть устаревшим." : "") : "");
        russianPane.quality.setVisibility(showWarning ? View.VISIBLE : View.GONE);
        basePane.quality.setText(showWarning ? "⚠ " + localizedWarning(warning, false) + (translationStale ? (isEnglish() ? " The translation may be out of date." : " 当前译文可能已过期。") : "") : "");
        basePane.quality.setVisibility(showWarning ? View.VISIBLE : View.GONE);
        boolean russianSourceAvailable = russianPending ? !pendingSource.isEmpty() : russianIsSpeaker && !currentSource.isEmpty();
        boolean baseSourceAvailable = basePending ? !pendingSource.isEmpty() : baseIsSpeaker && !currentSource.isEmpty();
        boolean russianEditable = russianPending || (!pendingTurnActive && russianIsSpeaker && !currentSource.isEmpty());
        boolean baseEditable = basePending || (!pendingTurnActive && baseIsSpeaker && !currentSource.isEmpty());
        russianPane.edit.setVisibility(russianEditable ? View.VISIBLE : View.GONE);
        basePane.edit.setVisibility(baseEditable ? View.VISIBLE : View.GONE);
        russianPane.discard.setVisibility(russianPending ? View.VISIBLE : View.GONE);
        basePane.discard.setVisibility(basePending ? View.VISIBLE : View.GONE);
        russianPane.retry.setVisibility(russianIsSpeaker && russianSourceAvailable ? View.VISIBLE : View.GONE);
        basePane.retry.setVisibility(baseIsSpeaker && baseSourceAvailable ? View.VISIBLE : View.GONE);
        russianPane.retry.setEnabled(!busy && (russianPending || (translationStale && russianSourceAvailable)));
        basePane.retry.setEnabled(!busy && (basePending || (translationStale && baseSourceAvailable)));
        russianPane.more.setVisibility(resultRoute == null && previousTurn == null ? View.GONE : View.VISIBLE); basePane.more.setVisibility(resultRoute == null && previousTurn == null ? View.GONE : View.VISIBLE);
        russianPane.details.setVisibility(russianPane.detailsOpen ? View.VISIBLE : View.GONE); basePane.details.setVisibility(basePane.detailsOpen ? View.VISIBLE : View.GONE);
    }
    private String pendingReceiverText(boolean russian) {
        return PendingTranslationPresentation.receiverText(pendingPhase, russian, isEnglish());
    }
    private void setPaneWeight(Pane pane, float weight) {
        LinearLayout.LayoutParams lp = (LinearLayout.LayoutParams) pane.card.getLayoutParams();
        if (lp == null || lp.weight != weight) { pane.card.setLayoutParams(new LinearLayout.LayoutParams(-1, 0, weight)); }
    }
    private boolean isPendingSpeaker(Pane pane) { return pendingRoute != null && pane.russian == pendingRoute.startsWith("ru-"); }
    private void configurePaneContent(Pane pane, boolean speaker, boolean receiver, boolean pendingSpeaker) {
        boolean hasResult = resultRoute != null;
        pane.sourceTitle.setText(pendingSpeaker ? (pane.russian ? "Новая фраза · проверьте текст" : (isEnglish() ? "New phrase · review text" : "新内容 · 请核对原文")) : pane.russian ? (pendingTurnActive ? "Исходная фраза · предыдущий ход" : (speaker ? "Ваша фраза" : "Исходная фраза · детали")) : (isEnglish() ? (pendingTurnActive ? "Previous original" : (speaker ? "Your words" : "Original · details")) : (pendingTurnActive ? "上一轮原文" : (speaker ? "你说的话" : "原文 · 详情"))));
        pane.translationTitle.setText(pendingTurnActive && receiver ? (pane.russian ? "Перевод новой фразы" : (isEnglish() ? "New translation" : "新一轮译文")) : pane.russian ? (receiver ? "Перевод для вас" : "Перевод · детали") : (isEnglish() ? (receiver ? "Translation for you" : "Translation · details") : (receiver ? "给你看的译文" : "译文 · 详情")));
        if (pendingSpeaker) pane.source.setText(pendingSource);
        pane.source.setTextSize(speaker ? 21 : 16); pane.source.setTypeface(null, speaker ? Typeface.BOLD : Typeface.NORMAL);
        pane.sourceTitle.setVisibility((pendingSpeaker || (hasResult && (speaker || pane.detailsOpen))) ? View.VISIBLE : View.GONE);
        pane.source.setVisibility((pendingSpeaker || (hasResult && (speaker || pane.detailsOpen))) ? View.VISIBLE : View.GONE);
        boolean showTranslation = pendingTurnActive && receiver || (!pendingTurnActive && hasResult && (receiver || pane.detailsOpen));
        pane.translationTitle.setVisibility(showTranslation ? View.VISIBLE : View.GONE);
        pane.translation.setVisibility(showTranslation ? View.VISIBLE : View.GONE);
        String label = pane.russian ? (pane.detailsOpen ? "Скрыть детали" : (previousTurn != null && !hasResult ? "История" : "Подробнее")) : (isEnglish() ? (pane.detailsOpen ? "Hide details" : (previousTurn != null && !hasResult ? "Previous result" : "Details")) : (pane.detailsOpen ? "收起详情" : (previousTurn != null && !hasResult ? "旧译文" : "更多详情")));
        pane.more.setText(label);
        if (pane.detailsOpen) {
            StringBuilder details = new StringBuilder();
            if (previousTurn != null) appendPreviousTurnDetails(details, pane, previousTurn);
            if (pendingTurnActive && !currentSource.isEmpty()) details.append(pane.russian ? "Предыдущий ход · оригинал: " : (isEnglish() ? "Previous turn · original: " : "上一轮原文：")).append(currentSource).append('\n');
            if (pendingTurnActive && !currentTranslation.isEmpty()) details.append(pane.russian ? "Предыдущий ход · перевод: " : (isEnglish() ? "Previous turn · translation: " : "上一轮译文：")).append(currentTranslation).append('\n');
            if (!currentIntermediate.isEmpty()) details.append(pane.russian ? "Промежуточный текст (English): " : (isEnglish() ? "Intermediate English: " : "中转英文：")).append(currentIntermediate).append('\n');
            if (!currentWarning.isEmpty()) details.append(pane.russian ? "Исходное предупреждение сервера: " : (isEnglish() ? "Original server warning: " : "服务端原始提醒：")).append(currentWarning);
            pane.details.setText(details.toString());
        }
    }
    private void appendPreviousTurnDetails(StringBuilder out, Pane pane, HistoryTurn history) {
        String route = history.route;
        String base = route.startsWith("ru-") ? route.substring(3) : route.substring(0, route.length() - 3);
        String pair = "en".equals(base) ? (pane.russian ? "Английский ↔ Русский" : (isEnglish() ? "English ↔ Russian" : "英语 ↔ 俄语")) : (pane.russian ? "Китайский ↔ Русский" : (isEnglish() ? "Chinese ↔ Russian" : "中文 ↔ 俄语"));
        if (pane.russian) out.append("Прежняя группа · ").append(pair).append(" (старый маршрут ").append(route).append(")\n");
        else if (isEnglish()) out.append("Previous result · old language pair ").append(pair).append(" (route ").append(route).append(")\n");
        else out.append("旧语言组结果 · ").append(pair).append("（旧路线 ").append(route).append("）\n");
        boolean russianSource = route.startsWith("ru-");
        String sourceLanguage = russianSource ? (pane.russian ? "Русский" : (isEnglish() ? "Russian" : "俄语")) : ("en".equals(base) ? (pane.russian ? "Английский" : (isEnglish() ? "English" : "英语")) : (pane.russian ? "Китайский" : (isEnglish() ? "Chinese" : "中文")));
        String targetLanguage = russianSource ? ("en".equals(base) ? (pane.russian ? "Английский" : (isEnglish() ? "English" : "英语")) : (pane.russian ? "Китайский" : (isEnglish() ? "Chinese" : "中文"))) : (pane.russian ? "Русский" : (isEnglish() ? "Russian" : "俄语"));
        out.append(pane.russian ? "Оригинал (" + sourceLanguage + "): " : (isEnglish() ? "Original (" + sourceLanguage + "): " : "原文（" + sourceLanguage + "）：")).append(history.source).append('\n');
        out.append(pane.russian ? "Перевод (" + targetLanguage + "): " : (isEnglish() ? "Translation (" + targetLanguage + "): " : "译文（" + targetLanguage + "）：")).append(history.translation).append('\n');
        if (history.intermediate != null && !history.intermediate.isEmpty()) out.append(pane.russian ? "Промежуточный текст (English): " : (isEnglish() ? "Intermediate English: " : "中转英文：")).append(history.intermediate).append('\n');
        if (history.warning != null && !history.warning.isEmpty()) out.append(pane.russian ? "Предупреждение предыдущего перевода: " : (isEnglish() ? "Previous translation warning: " : "旧译文风险提醒：")).append(localizedWarning(history.warning, pane.russian)).append('\n');
    }
    private String localizedWarning(String warning, boolean russian) {
        if (warning == null || warning.isEmpty()) return russian ? "Проверьте перевод." : (isEnglish() ? "Please review the translation." : "请核对译文。");
        StringBuilder out = new StringBuilder();
        boolean multi = warning.contains("多个地点") || warning.contains("出发地") || warning.contains("目的地");
        boolean date = warning.contains("日期"); boolean flight = warning.contains("航班");
        boolean place = warning.contains("地名") || warning.contains("地点") || warning.contains("机场");
        boolean number = warning.contains("数字"); boolean vehicle = warning.contains("车种") || warning.contains("火车");
        boolean negation = warning.contains("否定") || warning.contains("否定表达");
        if (russian) {
            if (multi) out.append("Проверьте пункт отправления и пункт назначения. ");
            if (date) out.append("Проверьте дату. ");
            if (flight) out.append("Проверьте статус рейса. ");
            if (place) out.append("Проверьте название места или код аэропорта. ");
            if (number) out.append("Проверьте числа. ");
            if (vehicle) out.append("Проверьте тип транспорта. ");
            if (negation) out.append("Проверьте, сохранено ли отрицание. ");
            return out.length() == 0 ? "Проверьте важные детали перевода." : out.toString().trim();
        }
        if (isEnglish()) {
            if (multi) out.append("Check the departure and destination. ");
            if (date) out.append("Check the date. ");
            if (flight) out.append("Check the flight status. ");
            if (place) out.append("Check the place name or airport code. ");
            if (number) out.append("Check the numbers. ");
            if (vehicle) out.append("Check the vehicle type. ");
            if (negation) out.append("Check that the negation was preserved. ");
            return out.length() == 0 ? "Please review important translation details." : out.toString().trim();
        }
        if (multi) out.append("请核对出发地和目的地。"); if (date) out.append("请核对日期。"); if (flight) out.append("请核对航班状态。");
        if (place) out.append("请核对地名或机场代码。"); if (number) out.append("请核对数字。"); if (vehicle) out.append("请核对交通工具类型。"); if (negation) out.append("请核对否定含义是否保留。");
        return out.length() == 0 ? "请核对译文中的重要信息。" : out.toString();
    }
    private void setBothState(String base, String russian) { hasOperationStatus = true; if (basePane != null) basePane.state.setText(base); if (russianPane != null) russianPane.state.setText(russian); }

    private OkHttpClient clientFor(Network wifi) { return new OkHttpClient.Builder().socketFactory(wifi.getSocketFactory()).proxy(Proxy.NO_PROXY).followRedirects(false).followSslRedirects(false).connectTimeout(5, TimeUnit.SECONDS).readTimeout(180, TimeUnit.SECONDS).writeTimeout(30, TimeUnit.SECONDS).callTimeout(210, TimeUnit.SECONDS).build(); }
    private JSONObject postJson(OkHttpClient client, String url, byte[] body, String media, String route) throws Exception {
        Request request = new Request.Builder().url(url).header("X-Request-ID", UUID.randomUUID().toString()).header("X-Translation-Route", route).post(RequestBody.create(body, MediaType.get(media))).build();
        try (Response response = client.newCall(request).execute()) { if (!response.isSuccessful()) throw new IOException("Mac 返回 HTTP " + response.code()); return new JSONObject(response.body().string()); }
    }
    private Network findWifiNetwork() {
        ConnectivityManager cm = (ConnectivityManager)getSystemService(Context.CONNECTIVITY_SERVICE); Network found = null;
        for (Network n : cm.getAllNetworks()) if (isWifi(cm, n) && isExpectedMacApSubnet(n)) { if (found != null) return null; found = n; }
        return found;
    }
    private boolean isWifi(ConnectivityManager cm, Network n) { NetworkCapabilities c = cm.getNetworkCapabilities(n); return c != null && c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI); }
    private boolean isExpectedMacApSubnet(Network n) {
        ConnectivityManager cm = (ConnectivityManager)getSystemService(Context.CONNECTIVITY_SERVICE); LinkProperties links = cm.getLinkProperties(n); if (links == null) return false;
        for (android.net.LinkAddress link : links.getLinkAddresses()) { InetAddress a = link.getAddress(); if (a instanceof Inet4Address) { byte[] b = a.getAddress(); if ((b[0]&255)==192 && (b[1]&255)==168 && (b[2]&255)==2 && (b[3]&255)!=0) return true; } }
        return false;
    }
    private boolean isAllowedEndpoint(String value) { return value.matches("10\\.10\\.10\\.1:8766"); }
    private String message(Exception e) { return e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage(); }
    private void setDrawerOpen(boolean open) { drawerOpen = open; scrim.setVisibility(open ? View.VISIBLE : View.GONE); drawer.setVisibility(open ? View.VISIBLE : View.GONE); }
    @Override public void onBackPressed() { if (drawerOpen) setDrawerOpen(false); else if (showingImagePage) showConversationPage(); else super.onBackPressed(); }
    @Override protected void onResume() { super.onResume(); refreshConnection(); }
    @Override protected void onDestroy() { destroyed = true; operationId++; imageOperationId++; main.removeCallbacks(healthRefresh); releaseRecorder(); worker.shutdownNow(); healthWorker.shutdownNow(); super.onDestroy(); }

    private int dp(float n) { return (int)(n * getResources().getDisplayMetrics().density + 0.5f); }
    private TextView text(String s, int size, boolean bold) { TextView t = new TextView(this); t.setText(s); t.setTextSize(size); if (bold) t.setTypeface(null, Typeface.BOLD); t.setPadding(0, dp(3), 0, dp(3)); return t; }
    private Button smallButton(String label) { Button b = new Button(this); b.setText(label); b.setTextSize(13); b.setAllCaps(false); return b; }
    private View gap(int height) { View v = new View(this); v.setLayoutParams(new LinearLayout.LayoutParams(1, dp(height))); return v; }
    private EditText field(String hint, String value) { EditText e = new EditText(this); e.setSingleLine(true); e.setHint(hint); e.setText(value); e.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS); return e; }
}
