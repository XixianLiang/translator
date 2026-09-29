package local.translator.mvp;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.media.AudioFormat;
import android.media.AudioRecord;
import android.media.MediaRecorder;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.LinkProperties;
import android.os.Bundle;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.Button;
import android.widget.ArrayAdapter;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.TextView;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.Proxy;

import okhttp3.MediaType;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.RequestBody;
import okhttp3.Response;

public final class MainActivity extends Activity {
    private static final int SAMPLE_RATE = 16000;
    private static final int MAX_BYTES = 2 * 1024 * 1024;
    private static final long MAX_RECORD_MS = 60_000;
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private EditText hostField;
    private Spinner languageField;
    private LinearLayout sidebar;
    private View drawerScrim;
    private boolean drawerOpen;
    private TextView status, intermediateResult, translatedResult, qualityResult, directionLabel;
    private EditText sourceResult;
    private EditText typedInput;
    private Button myButton, otherButton, retransButton, typedMineButton, typedOtherButton;
    private volatile boolean recording;
    private AudioRecord recorder;
    private ByteArrayOutputStream pcm;
    private Thread recordThread;
    private long recordingStarted;
    private volatile String recordingError;
    private Button activeButton;
    private String activeRoute;
    private String resultRoute;
    private Button permissionPendingButton;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        FrameLayout frame = new FrameLayout(this);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(20, 18, 20, 16);
        root.setBackgroundColor(0xfff5f6f8);

        LinearLayout top = new LinearLayout(this); top.setGravity(Gravity.CENTER_VERTICAL);
        TextView title = new TextView(this); title.setText("面对面翻译"); title.setTextSize(22); title.setTypeface(null, Typeface.BOLD);
        Button menu = new Button(this); menu.setText("☰ 设置");
        menu.setOnClickListener(v -> setDrawerOpen(!drawerOpen));
        top.addView(title, new LinearLayout.LayoutParams(0, -2, 1)); top.addView(menu);
        root.addView(top);

        sidebar = new LinearLayout(this); sidebar.setOrientation(LinearLayout.VERTICAL); sidebar.setPadding(12, 6, 12, 12);
        sidebar.setBackgroundColor(0xffe8edf4);
        TextView settingsTitle = label("连接与语言"); settingsTitle.setTypeface(null, Typeface.BOLD); sidebar.addView(settingsTitle);
        hostField = field("Mac 地址", "10.10.10.1:8766"); sidebar.addView(hostField);
        sidebar.addView(label("语言组"));
        languageField = new Spinner(this);
        languageField.setAdapter(new ArrayAdapter<>(this, android.R.layout.simple_spinner_dropdown_item,
                new String[]{"中文 ↔ 俄语", "英语 ↔ 俄语"}));
        languageField.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(android.widget.AdapterView<?> p, View v, int position, long id) { updateDirections(); }
            @Override public void onNothingSelected(android.widget.AdapterView<?> p) { }
        });
        sidebar.addView(languageField);
        TextView networkHint = label("请先加入 Mac 热点。上传仅使用已验证的 Wi-Fi 网络，不会回退到蜂窝网络。");
        sidebar.addView(networkHint);
        directionLabel = label(""); directionLabel.setTextSize(15); directionLabel.setPadding(0, 12, 0, 4); root.addView(directionLabel);
        TextView instruction = label("按住按钮说话，松开后自动识别和翻译"); instruction.setTextColor(0xff5d6672); root.addView(instruction);
        myButton = talkButton("我说"); otherButton = talkButton("对方说");
        myButton.setOnTouchListener((v, e) -> onRecordTouch(myButton, true, e));
        otherButton.setOnTouchListener((v, e) -> onRecordTouch(otherButton, false, e));
        root.addView(myButton); root.addView(otherButton);

        TextView typedHeading = label("直接打字翻译（无需麦克风）"); typedHeading.setTypeface(null, Typeface.BOLD);
        typedHeading.setPadding(0, 12, 0, 2); root.addView(typedHeading);
        typedInput = new EditText(this); typedInput.setTextSize(17); typedInput.setMinLines(2);
        typedInput.setGravity(Gravity.TOP); typedInput.setHint("在这里输入要翻译的内容");
        typedInput.setInputType(android.text.InputType.TYPE_CLASS_TEXT | android.text.InputType.TYPE_TEXT_FLAG_MULTI_LINE | android.text.InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        root.addView(typedInput);
        LinearLayout typedActions = new LinearLayout(this); typedActions.setOrientation(LinearLayout.HORIZONTAL);
        typedMineButton = new Button(this); typedMineButton.setAllCaps(false);
        typedOtherButton = new Button(this); typedOtherButton.setAllCaps(false);
        typedMineButton.setOnClickListener(v -> translateTypedText(true));
        typedOtherButton.setOnClickListener(v -> translateTypedText(false));
        typedActions.addView(typedMineButton, new LinearLayout.LayoutParams(0, -2, 1));
        typedActions.addView(typedOtherButton, new LinearLayout.LayoutParams(0, -2, 1));
        root.addView(typedActions);

        status = label("已就绪"); status.setTextSize(15); status.setPadding(0, 14, 0, 8); root.addView(status);
        ScrollView results = new ScrollView(this);
        LinearLayout card = new LinearLayout(this); card.setOrientation(LinearLayout.VERTICAL); card.setPadding(16, 14, 16, 18);
        card.setBackgroundColor(0xffffffff);
        TextView resultHeading = label("最近一轮"); resultHeading.setTypeface(null, Typeface.BOLD); card.addView(resultHeading);
        qualityResult = resultLine(""); qualityResult.setTextColor(0xffb3261e); qualityResult.setVisibility(View.GONE); card.addView(qualityResult);
        TextView sourceHeading = label("原文（可编辑）"); sourceHeading.setTypeface(null, Typeface.BOLD); card.addView(sourceHeading);
        sourceResult = new EditText(this); sourceResult.setTextSize(17); sourceResult.setMinLines(2); sourceResult.setGravity(Gravity.TOP);
        sourceResult.setHint("识别出的原文会显示在这里"); card.addView(sourceResult);
        retransButton = new Button(this); retransButton.setText("重新翻译"); retransButton.setAllCaps(false); retransButton.setEnabled(false);
        retransButton.setOnClickListener(v -> translateEditedText()); card.addView(retransButton);
        intermediateResult = resultLine("中间英文："); intermediateResult.setVisibility(View.GONE); card.addView(intermediateResult);
        translatedResult = resultLine("译文："); translatedResult.setTypeface(null, Typeface.BOLD); card.addView(translatedResult);
        results.addView(card); root.addView(results, new LinearLayout.LayoutParams(-1, 0, 1));
        frame.addView(root, new FrameLayout.LayoutParams(-1, -1));
        drawerScrim = new View(this); drawerScrim.setBackgroundColor(0x66000000); drawerScrim.setVisibility(View.GONE);
        drawerScrim.setOnClickListener(v -> setDrawerOpen(false));
        frame.addView(drawerScrim, new FrameLayout.LayoutParams(-1, -1));
        sidebar.setVisibility(View.GONE);
        sidebar.setElevation(12 * getResources().getDisplayMetrics().density);
        FrameLayout.LayoutParams drawerParams = new FrameLayout.LayoutParams(
                Math.min((int) (320 * getResources().getDisplayMetrics().density),
                        getResources().getDisplayMetrics().widthPixels - (int) (48 * getResources().getDisplayMetrics().density)),
                -1, Gravity.LEFT | Gravity.TOP);
        frame.addView(sidebar, drawerParams);
        setContentView(frame);
        updateDirections();
    }

    private TextView label(String text) { TextView view = new TextView(this); view.setText(text); view.setTextSize(14); view.setPadding(0, 5, 0, 5); return view; }
    private void setDrawerOpen(boolean open) {
        drawerOpen = open;
        if (open) {
            drawerScrim.setVisibility(View.VISIBLE); sidebar.setVisibility(View.VISIBLE);
            sidebar.post(() -> { sidebar.setTranslationX(-sidebar.getWidth()); sidebar.animate().translationX(0).setDuration(180).start(); });
        } else {
            drawerScrim.setVisibility(View.GONE); sidebar.setVisibility(View.GONE);
        }
    }

    @Override public void onBackPressed() {
        if (drawerOpen) setDrawerOpen(false);
        else super.onBackPressed();
    }
    private TextView resultLine(String text) { TextView v = label(text); v.setTextSize(17); v.setPadding(0, 10, 0, 10); return v; }
    private Button talkButton(String title) { Button b = new Button(this); b.setText(title); b.setTextSize(20); b.setAllCaps(false); b.setMinHeight(66); return b; }
    private EditText field(String hint, String value) { EditText f = new EditText(this); f.setSingleLine(true); f.setHint(hint); f.setText(value); return f; }

    private void updateDirections() {
        if (myButton == null || languageField == null) return;
        boolean english = languageField.getSelectedItemPosition() == 1;
        String mine = english ? "英语" : "中文";
        String theirs = "俄语";
        myButton.setText("我说  ·  " + mine + " → " + theirs);
        otherButton.setText("对方说  ·  " + theirs + " → " + mine);
        typedMineButton.setText("我输入  ·  " + mine + " → " + theirs);
        typedOtherButton.setText("对方输入  ·  " + theirs + " → " + mine);
        directionLabel.setText("当前语言：" + mine + " ↔ " + theirs);
    }

    private void translateTypedText(boolean mine) {
        String source = typedInput.getText().toString().trim();
        if (source.isEmpty()) { showStatus("请先输入要翻译的内容"); typedInput.requestFocus(); return; }
        boolean english = languageField.getSelectedItemPosition() == 1;
        String my = english ? "en" : "zh";
        String route = mine ? my + "-ru" : "ru-" + my;
        String host = hostField.getText().toString().trim();
        if (host.isEmpty() || !isAllowedEndpoint(host)) { showStatus("请在设置中检查 Mac 地址"); return; }
        Network wifi = findWifiNetwork();
        if (wifi == null) { showStatus("未发现已验证的 Mac 热点 Wi-Fi，请加入热点后重试"); return; }
        resultRoute = route;
        sourceResult.setText(source);
        retransButton.setEnabled(false);
        typedMineButton.setEnabled(false); typedOtherButton.setEnabled(false);
        myButton.setEnabled(false); otherButton.setEnabled(false);
        qualityResult.setVisibility(View.GONE); intermediateResult.setVisibility(View.GONE);
        translatedResult.setText("译文：翻译中…"); showStatus("正在翻译输入内容 · " + route);
        worker.execute(() -> {
            try {
                JSONObject payload = new JSONObject().put("source_text", source);
                JSONObject body = postJson(clientFor(wifi), "http://" + host + "/translate",
                        payload.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8),
                        "application/json; charset=utf-8", route);
                displayTranslation(body, source, route);
            } catch (Exception e) {
                String error = message(e);
                runOnUiThread(() -> { status.setText("翻译失败：" + error); translatedResult.setText("译文：未完成"); });
            } finally {
                runOnUiThread(() -> {
                    myButton.setEnabled(true); otherButton.setEnabled(true);
                    typedMineButton.setEnabled(true); typedOtherButton.setEnabled(true);
                    retransButton.setEnabled(!sourceResult.getText().toString().trim().isEmpty());
                });
            }
        });
    }

    private boolean onRecordTouch(Button button, boolean mine, MotionEvent event) {
        if (event.getAction() == MotionEvent.ACTION_DOWN) { startRecording(button, mine); return true; }
        if (event.getAction() == MotionEvent.ACTION_UP) { finishRecording(); return true; }
        if (event.getAction() == MotionEvent.ACTION_CANCEL) { cancelRecording(); return true; }
        return true;
    }

    private void startRecording(Button button, boolean mine) {
        if (recorder != null || !myButton.isEnabled()) return;
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            permissionPendingButton = button;
            requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, 1);
            return;
        }
        int min = AudioRecord.getMinBufferSize(SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT);
        if (min <= 0) { showStatus("设备无法启动 16 kHz 录音"); return; }
        try {
            boolean english = languageField.getSelectedItemPosition() == 1;
            String my = english ? "en" : "zh";
            String other = "ru";
            activeRoute = mine ? my + "-" + other : other + "-" + my;
            activeButton = button;
            recorder = new AudioRecord(MediaRecorder.AudioSource.MIC, SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, Math.max(min, 6400));
            if (recorder.getState() != AudioRecord.STATE_INITIALIZED) throw new IllegalStateException("录音初始化失败");
            pcm = new ByteArrayOutputStream(); recording = true; recordingStarted = System.currentTimeMillis(); recordingError = null;
            recorder.startRecording(); button.setText("正在录音… 松开后发送"); showStatus("正在录音（16 kHz 单声道）");
            recordThread = new Thread(() -> {
                byte[] buffer = new byte[3200];
                try {
                    while (recording && System.currentTimeMillis() - recordingStarted < MAX_RECORD_MS) {
                        int n = recorder.read(buffer, 0, buffer.length);
                        if (n > 0) synchronized (pcm) { if (pcm.size() + n > MAX_BYTES) { recording = false; break; } pcm.write(buffer, 0, n); }
                        else if (n < 0) { recordingError = "麦克风读取失败 (" + n + ")"; recording = false; break; }
                    }
                } catch (RuntimeException e) { recordingError = "麦克风读取失败：" + message(e); recording = false; }
            }, "pcm-capture"); recordThread.start();
        } catch (Exception e) { releaseRecorder(); showStatus("录音错误：" + message(e)); }
    }

    @Override public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        if (requestCode != 1 || permissionPendingButton == null) return;
        permissionPendingButton = null;
        if (grantResults.length > 0 && grantResults[0] == PackageManager.PERMISSION_GRANTED)
            showStatus("麦克风权限已授予；再次按住语音按钮即可录音");
        else showStatus("未授予麦克风权限；仍可使用打字翻译，按住语音按钮可再次请求权限");
    }

    private void finishRecording() {
        if (recorder == null) return;
        recording = false;
        try { recordThread.join(1000); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        byte[] audio; synchronized (pcm) { audio = pcm.toByteArray(); }
        releaseRecorder(); updateDirections();
        if (recordingError != null) { showStatus(recordingError); return; }
        if (audio.length < 3200) { showStatus("录音太短，请至少按住 0.1 秒"); return; }
        if (audio.length >= MAX_BYTES) { showStatus("录音达到 2 MiB 限制，请缩短录音"); return; }
        resultRoute = activeRoute;
        sendAudio(audio, activeRoute);
    }

    private void cancelRecording() {
        if (recorder == null) return;
        recording = false;
        try { if (recordThread != null) recordThread.join(1000); }
        catch (InterruptedException e) { Thread.currentThread().interrupt(); }
        releaseRecorder();
        updateDirections();
        showStatus("录音已取消");
    }

    private void releaseRecorder() { recording = false; if (recorder != null) { try { recorder.stop(); } catch (RuntimeException ignored) { } recorder.release(); recorder = null; } }

    private void sendAudio(byte[] audio, String route) {
        String host = hostField.getText().toString().trim();
        if (host.isEmpty()) { showStatus("请在侧边栏填写 Mac 地址"); return; }
        if (!isAllowedEndpoint(host)) { showStatus("请输入热点地址 10.10.10.1:8766"); return; }
        Network wifi = findWifiNetwork();
        if (wifi == null) { showStatus("未发现已验证的 Mac 热点 Wi-Fi，请加入热点后重试"); return; }
        myButton.setEnabled(false); otherButton.setEnabled(false); retransButton.setEnabled(false); showStatus("正在通过 Wi-Fi 识别语音…");
        qualityResult.setVisibility(View.GONE); sourceResult.setText(""); intermediateResult.setVisibility(View.GONE); translatedResult.setText("译文：等待识别…");
        worker.execute(() -> {
            try {
                OkHttpClient client = clientFor(wifi);
                JSONObject recognized = postJson(client, "http://" + host + "/recognize", audio,
                        "audio/L16; rate=16000; channels=1", route);
                String source = recognized.optString("source_text", "").trim();
                runOnUiThread(() -> {
                    sourceResult.setText(source);
                    retransButton.setEnabled(!source.isEmpty());
                    translatedResult.setText("译文：正在自动翻译…");
                    status.setText("已显示听写原文，正在翻译 · " + route);
                });
                JSONObject translated = postJson(client, "http://" + host + "/translate",
                        new JSONObject().put("source_text", source).toString().getBytes(java.nio.charset.StandardCharsets.UTF_8),
                        "application/json; charset=utf-8", route);
                displayTranslation(translated, source, route);
            } catch (Exception e) {
                String error = message(e);
                runOnUiThread(() -> {
                    status.setText("识别或翻译失败：" + error);
                    intermediateResult.setVisibility(View.GONE);
                    translatedResult.setText("译文：未完成");
                    qualityResult.setText("⚠ 原文如已显示，可修改后点“重新翻译”。");
                    qualityResult.setVisibility(View.VISIBLE);
                });
            }
            finally { runOnUiThread(() -> { myButton.setEnabled(true); otherButton.setEnabled(true); retransButton.setEnabled(!sourceResult.getText().toString().trim().isEmpty()); }); }
        });
    }

    private OkHttpClient clientFor(Network wifi) {
        return new OkHttpClient.Builder().socketFactory(wifi.getSocketFactory())
                .proxy(Proxy.NO_PROXY).followRedirects(false).followSslRedirects(false)
                .connectTimeout(5, TimeUnit.SECONDS).readTimeout(180, TimeUnit.SECONDS)
                .writeTimeout(30, TimeUnit.SECONDS).callTimeout(210, TimeUnit.SECONDS).build();
    }

    private JSONObject postJson(OkHttpClient client, String url, byte[] body, String mediaType, String route) throws Exception {
        Request request = new Request.Builder().url(url).header("X-Request-ID", UUID.randomUUID().toString())
                .header("X-Translation-Route", route)
                .post(RequestBody.create(body, MediaType.get(mediaType))).build();
        try (Response response = client.newCall(request).execute()) {
            if (!response.isSuccessful()) throw new IOException("Mac 返回 HTTP " + response.code());
            return new JSONObject(response.body().string());
        }
    }

    private void displayTranslation(JSONObject body, String input, String route) {
        runOnUiThread(() -> {
            if (!sourceResult.getText().toString().trim().equals(input.trim())) {
                status.setText("自动译文对应识别原文；原文已修改，请点“重新翻译”更新");
                translatedResult.setText("译文：原文修改后尚未重译");
                return;
            }
            status.setText("完成 · " + route + " · " + body.optLong("inference_ms", 0) + " ms");
            showQuality(body);
            String intermediate = body.optString("intermediate_text", "");
            if (intermediate.isEmpty()) intermediateResult.setVisibility(View.GONE);
            else { intermediateResult.setText("中间英文：" + intermediate); intermediateResult.setVisibility(View.VISIBLE); }
            translatedResult.setText("译文：" + body.optString("text", "（无翻译结果）"));
        });
    }

    private void showQuality(JSONObject body) {
        String quality = body.optString("quality_status", "ok");
        String warning = body.optString("quality_warning", "");
        if ("review".equals(quality)) {
            qualityResult.setText("⚠ 请核对：" + (warning.isEmpty() ? "专名或语义可能有误。" : warning));
            qualityResult.setVisibility(View.VISIBLE);
        } else qualityResult.setVisibility(View.GONE);
    }

    private void translateEditedText() {
        String source = sourceResult.getText().toString().trim();
        String route = resultRoute;
        if (source.isEmpty() || route == null) { showStatus("请先获得或输入原文"); return; }
        Network wifi = findWifiNetwork();
        String host = hostField.getText().toString().trim();
        if (wifi == null || !isAllowedEndpoint(host)) { showStatus("请连接 Mac 热点并检查地址"); return; }
        retransButton.setEnabled(false); showStatus("正在重新翻译修改后的原文…");
        translatedResult.setText("译文：重新翻译中…");
        worker.execute(() -> {
            try {
                JSONObject payload = new JSONObject().put("source_text", source);
                JSONObject body = postJson(clientFor(wifi), "http://" + host + "/translate",
                        payload.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8), "application/json; charset=utf-8", route);
                displayTranslation(body, source, route);
            } catch (Exception e) { showStatus("重新翻译失败：" + message(e)); }
            finally { runOnUiThread(() -> retransButton.setEnabled(!sourceResult.getText().toString().trim().isEmpty())); }
        });
    }

    private Network findWifiNetwork() {
        ConnectivityManager cm = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE);
        Network found = null;
        for (Network network : cm.getAllNetworks()) if (isWifi(cm, network) && isExpectedMacApSubnet(network)) {
            if (found != null) return null;
            found = network;
        }
        return found;
    }
    private boolean isWifi(ConnectivityManager cm, Network network) { NetworkCapabilities c = cm.getNetworkCapabilities(network); return c != null && c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI); }
    private boolean isExpectedMacApSubnet(Network wifi) {
        ConnectivityManager cm = (ConnectivityManager) getSystemService(Context.CONNECTIVITY_SERVICE); LinkProperties links = cm.getLinkProperties(wifi);
        if (links == null) return false;
        for (android.net.LinkAddress link : links.getLinkAddresses()) { InetAddress a = link.getAddress(); if (a instanceof Inet4Address) { byte[] b = a.getAddress(); if ((b[0]&255)==192 && (b[1]&255)==168 && (b[2]&255)==2 && (b[3]&255)!=0) return true; } }
        return false;
    }
    private boolean isAllowedEndpoint(String value) { return value.matches("10\\.10\\.10\\.1:8766"); }
    private String message(Exception e) { return e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage(); }
    private void showStatus(String text) { runOnUiThread(() -> status.setText(text)); }
    @Override protected void onDestroy() { releaseRecorder(); worker.shutdownNow(); super.onDestroy(); }
}
