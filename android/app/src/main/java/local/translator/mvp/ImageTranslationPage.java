package local.translator.mvp;

import android.app.AlertDialog;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Matrix;
import android.graphics.RectF;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** A separate, upright page for translating Russian text in a selected image. */
final class ImageTranslationPage extends LinearLayout {
    interface Listener {
        void onTakePhoto();
        void onChooseFromGallery();
        void onTranslate(byte[] image, String mimeType, String route);
        void onBack();
    }

    private final Listener listener;
    private final TextView routeLabel, status, sourceText, translationText, warningText;
    private final TextView title, intro, zoomHint, sourceHeading, translationHeading, warningHeading;
    private final ImageView preview;
    private final Button backButton, cameraButton, galleryButton, sendButton;
    private byte[] originalBytes;
    private String originalMime;
    private Bitmap originalBitmap, translatedBitmap;
    private String route = "ru-zh";
    private String translatedRoute;
    private boolean busy, english;
    private int pageState;
    private String failureMessage = "";
    private static final int EMPTY = 0, READING = 1, LOADED = 2, LOADING = 3, FAILURE = 4, DONE = 5;

    ImageTranslationPage(Context context, Listener listener) {
        super(context);
        this.listener = listener;
        setOrientation(VERTICAL);
        setBackgroundColor(0xfff3f4f6);

        LinearLayout header = new LinearLayout(context);
        header.setGravity(Gravity.CENTER_VERTICAL);
        header.setPadding(dp(10), dp(4), dp(10), dp(4));
        backButton = button("‹  对话");
        header.addView(backButton);
        title = label("图片翻译", 19, true);
        title.setGravity(Gravity.CENTER);
        header.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
        TextView spacer = label("", 14, false);
        header.addView(spacer, new LinearLayout.LayoutParams(dp(62), -2));
        backButton.setOnClickListener(v -> listener.onBack());
        addView(header, new LinearLayout.LayoutParams(-1, -2));

        ScrollView scroll = new ScrollView(context);
        scroll.setFillViewport(true);
        scroll.setVerticalScrollBarEnabled(true);
        scroll.setScrollbarFadingEnabled(false);
        LinearLayout body = new LinearLayout(context);
        body.setOrientation(VERTICAL);
        body.setPadding(dp(16), dp(8), dp(16), dp(20));
        scroll.addView(body);
        addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1));

        routeLabel = label("Русский → 中文", 15, true);
        routeLabel.setPadding(0, dp(4), 0, dp(4));
        body.addView(routeLabel);
        intro = label("选择俄文图片，Mac 会识别文字、翻译并生成译文图片。", 13, false);
        body.addView(intro);

        LinearLayout actions = new LinearLayout(context);
        actions.setGravity(Gravity.CENTER_VERTICAL);
        cameraButton = button("拍照");
        galleryButton = button("从相册选择");
        sendButton = button("翻译图片");
        sendButton.setEnabled(false);
        actions.addView(cameraButton, new LinearLayout.LayoutParams(0, -2, 1));
        actions.addView(galleryButton, new LinearLayout.LayoutParams(0, -2, 1));
        body.addView(actions);
        body.addView(sendButton, new LinearLayout.LayoutParams(-1, -2));
        cameraButton.setOnClickListener(v -> listener.onTakePhoto());
        galleryButton.setOnClickListener(v -> listener.onChooseFromGallery());
        sendButton.setOnClickListener(v -> send());

        status = label("请选择一张图片。", 14, false);
        status.setPadding(0, dp(4), 0, dp(6));
        body.addView(status);

        preview = new ImageView(context);
        preview.setAdjustViewBounds(true);
        preview.setScaleType(ImageView.ScaleType.FIT_CENTER);
        preview.setBackgroundColor(0xffe2e5e9);
        preview.setContentDescription("图片预览；点按可放大");
        LinearLayout.LayoutParams previewParams = new LinearLayout.LayoutParams(-1, dp(280));
        previewParams.topMargin = dp(4);
        body.addView(preview, previewParams);
        zoomHint = label("点按图片可放大并拖动查看。", 12, false);
        body.addView(zoomHint);
        preview.setOnClickListener(v -> showZoomPreview());

        sourceText = label("", 15, false);
        translationText = label("", 17, true);
        warningText = label("", 14, false);
        warningText.setTextColor(0xff8a4b00);
        sourceHeading = addSection(body, "识别原文", sourceText);
        translationHeading = addSection(body, "翻译", translationText);
        warningHeading = addSection(body, "需要核对", warningText);
        refreshControls();
    }

    void setLanguage(boolean english) {
        boolean changed = this.english != english;
        String previousRoute = route;
        boolean cancelledInFlight = changed && !previousRoute.equals(english ? "ru-en" : "ru-zh") && busy;
        this.english = english;
        route = english ? "ru-en" : "ru-zh";
        if (cancelledInFlight) {
            busy = false; pageState = FAILURE;
            failureMessage = english ? "Language changed. Tap Translate again." : "语种已更改，请重新翻译。";
        }
        if (changed && !previousRoute.equals(route) && translatedBitmap != null) {
            translatedBitmap = null;
            translationText.setText(english ? "Translate again for the new target language." : "请为新的目标语种重新翻译。");
            warningText.setText(english ? "None" : "无");
            if (originalBitmap != null) preview.setImageBitmap(originalBitmap);
            if (!cancelledInFlight) pageState = LOADED;
        }
        updateLanguageLabels();
    }

    boolean isBusy() { return busy; }

    void setSelectedImage(byte[] bytes, String mimeType, Bitmap bitmap) {
        busy = false;
        originalBytes = bytes;
        originalMime = mimeType;
        originalBitmap = bitmap;
        translatedBitmap = null;
        translatedRoute = null;
        preview.setImageBitmap(originalBitmap);
        sourceText.setText(""); translationText.setText(""); warningText.setText("");
        pageState = LOADED; failureMessage = ""; updateStatus();
        refreshControls();
    }

    void setReading() {
        busy = true;
        originalBytes = null; originalMime = null; originalBitmap = null; translatedBitmap = null;
        translatedRoute = null;
        preview.setImageDrawable(null);
        sourceText.setText(""); translationText.setText(""); warningText.setText("");
        pageState = READING; updateStatus();
        refreshControls();
    }

    byte[] getOriginalBytes() { return originalBytes; }
    String getOriginalMime() { return originalMime; }
    String getRoute() { return route; }
    boolean hasStaleTranslation() {
        return originalBytes != null && translatedRoute != null && !translatedRoute.equals(route);
    }
    void translateStaleImage() { if (hasStaleTranslation()) send(); }

    void setLoading() {
        busy = true;
        pageState = LOADING; updateStatus();
        refreshControls();
    }

    void setFailure(String message) {
        busy = false;
        pageState = FAILURE; failureMessage = english ? englishError(message) : message; updateStatus();
        refreshControls();
    }

    void setCancelled() {
        setFailure(english ? "Request cancelled because you left this page" : "已离开图片页，请返回后重试");
    }

    void setResult(Bitmap bitmap, String source, String translation, String warning, String resultRoute) {
        busy = false;
        pageState = DONE; failureMessage = "";
        translatedBitmap = bitmap;
        translatedRoute = resultRoute;
        sourceText.setText(source == null || source.isEmpty() ? (english ? "No text recognized." : "未识别到文字。") : source);
        translationText.setText(translation == null || translation.isEmpty() ? (english ? "No translation available." : "没有可显示的译文。") : translation);
        warningText.setText(warning == null || warning.isEmpty() ? (english ? "None" : "无") : warning);
        updateStatus();
        showResult();
        refreshControls();
    }

    private void send() {
        if (busy || originalBytes == null) return;
        listener.onTranslate(originalBytes, originalMime, route);
    }

    private void refreshControls() {
        cameraButton.setEnabled(!busy);
        galleryButton.setEnabled(!busy);
        sendButton.setEnabled(!busy && originalBytes != null);
    }

    private void updateLanguageLabels() {
        title.setText(english ? "Image translation" : "图片翻译");
        backButton.setText(english ? "‹  Conversation" : "‹  对话");
        routeLabel.setText(english ? "Русский → English" : "Русский → 中文");
        intro.setText(english ? "Take a photo or choose a Russian image. Mac will recognize, translate, and redraw its text." : "拍摄或选择俄文图片，Mac 会识别文字、翻译并生成译文图片。");
        cameraButton.setText(english ? "Take photo" : "拍照");
        galleryButton.setText(english ? "Choose from gallery" : "从相册选择");
        sendButton.setText(english ? "Translate image" : "翻译图片");
        preview.setContentDescription(english ? "Image preview; tap to zoom" : "图片预览；点按可放大");
        zoomHint.setText(english ? "Tap the image to zoom and pan." : "点按图片可放大并拖动查看。");
        sourceHeading.setText(english ? "Recognized source" : "识别原文");
        translationHeading.setText(english ? "Translation" : "翻译");
        warningHeading.setText(english ? "Review" : "需要核对");
        updateStatus();
    }

    private void updateStatus() {
        String message;
        switch (pageState) {
            case READING: message = english ? "Loading image…" : "正在载入图片…"; break;
            case LOADED: message = english ? "Image ready. Check the target language and translate." : "图片已载入。确认语种后开始翻译。"; break;
            case LOADING: message = english ? "Uploading and translating… Large images may take a few minutes." : "正在上传并翻译图片… 图片较大时可能需要几分钟。"; break;
            case FAILURE: message = english ? "Translation failed: " + failureMessage + ". Retry or choose another image." : "翻译失败：" + failureMessage + "。可重试或重新选择图片。"; break;
            case DONE: message = english ? "Translation complete. Tap the image to zoom." : "翻译完成。点按图片可放大查看。"; break;
            default: message = english ? "Choose an image to begin." : "请选择一张图片。"; break;
        }
        status.setText(message);
    }

    private String englishError(String message) {
        if (message == null) return "Unknown error";
        if (message.contains("超过") && message.contains("12 MiB")) return "Image exceeds the 12 MiB limit";
        if (message.contains("仅支持") || message.contains("格式不受支持")) return "Unsupported format. Choose JPEG, PNG, HEIC, HEIF, or WebP";
        if (message.contains("图片为空")) return "The selected image is empty";
        if (message.contains("无法读取")) return "Unable to read the selected image";
        if (message.contains("无法预览")) return "This image format can’t be previewed on this device";
        if (message.contains("无法打开系统图片选择器")) return "Unable to open the system image picker";
        if (message.contains("无法打开相机")) return "Unable to open the camera";
        if (message.contains("无法创建照片")) return "Unable to create a photo";
        if (message.contains("Mac 图片服务返回 HTTP")) return message.replace("Mac 图片服务返回 HTTP", "Mac image service returned HTTP");
        if (message.contains("Mac 图片服务暂不可用")) return "The Mac image service is unavailable or local inference failed";
        if (message.contains("图片服务没有返回结果")) return "The Mac image service returned no result";
        if (message.contains("响应缺少重绘图片")) return "The response did not contain a translated image";
        if (message.contains("无法解码 Mac 返回的译文图片")) return "Unable to decode the translated image from Mac";
        if (message.contains("请连接已验证的 Mac 热点 Wi‑Fi")) return "Connect to the verified Mac hotspot Wi-Fi";
        if (message.contains("未收到图片长度")) return "The Mac image service did not receive the image length";
        if (message.contains("仅支持俄文→中文或俄文→英文")) return "Image translation supports Russian to Chinese or English";
        if (message.contains("语种已更改")) return "Language changed. Tap Translate again";
        return message;
    }

    private void showResult() {
        if (translatedBitmap == null) return;
        preview.setImageBitmap(translatedBitmap);
    }

    private void showZoomPreview() {
        Bitmap bitmap = translatedBitmap != null ? translatedBitmap : originalBitmap;
        if (bitmap == null) return;
        ZoomImageView zoom = new ZoomImageView(getContext());
        zoom.setImageBitmap(bitmap);
        int height = getResources().getDisplayMetrics().heightPixels - dp(120);
        AlertDialog dialog = new AlertDialog.Builder(getContext())
                .setView(zoom)
                .setPositiveButton(english ? "Close" : "关闭", null)
                .create();
        dialog.show();
        if (dialog.getWindow() != null) dialog.getWindow().setLayout(-1, Math.max(dp(280), height));
    }

    private TextView addSection(LinearLayout body, String title, TextView content) {
        TextView heading = label(title, 13, true);
        heading.setPadding(0, dp(12), 0, dp(2));
        body.addView(heading);
        content.setTextIsSelectable(true);
        body.addView(content);
        return heading;
    }

    private Button button(String text) {
        Button button = new Button(getContext());
        button.setAllCaps(false); button.setText(text); button.setTextSize(14);
        return button;
    }

    private TextView label(String text, int size, boolean bold) {
        TextView view = new TextView(getContext());
        view.setText(text); view.setTextSize(size);
        if (bold) view.setTypeface(null, android.graphics.Typeface.BOLD);
        view.setPadding(0, dp(3), 0, dp(3));
        return view;
    }

    private int dp(float value) {
        return (int)(value * getResources().getDisplayMetrics().density + 0.5f);
    }

    private final class ZoomImageView extends ImageView {
        private final Matrix matrix = new Matrix();
        private final ScaleGestureDetector detector;
        private float lastX, lastY, scale = 1f;
        private boolean dragging;
        ZoomImageView(Context context) {
            super(context);
            setScaleType(ScaleType.MATRIX);
            detector = new ScaleGestureDetector(context, new ScaleGestureDetector.SimpleOnScaleGestureListener() {
                @Override public boolean onScale(ScaleGestureDetector detector) {
                    float next = Math.max(1f, Math.min(8f, scale * detector.getScaleFactor()));
                    float factor = next / scale; scale = next;
                    matrix.postScale(factor, factor, detector.getFocusX(), detector.getFocusY());
                    setImageMatrix(matrix); return true;
                }
            });
        }
        @Override protected void onSizeChanged(int w, int h, int oldw, int oldh) {
            super.onSizeChanged(w, h, oldw, oldh);
            Bitmap bitmap = getDrawable() instanceof android.graphics.drawable.BitmapDrawable
                    ? ((android.graphics.drawable.BitmapDrawable)getDrawable()).getBitmap() : null;
            if (bitmap == null || w <= 0 || h <= 0) return;
            matrix.setRectToRect(new RectF(0, 0, bitmap.getWidth(), bitmap.getHeight()),
                    new RectF(0, 0, w, h), Matrix.ScaleToFit.CENTER);
            scale = 1f; setImageMatrix(matrix);
        }
        @Override public boolean onTouchEvent(MotionEvent event) {
            detector.onTouchEvent(event);
            switch (event.getActionMasked()) {
                case MotionEvent.ACTION_DOWN: lastX = event.getX(); lastY = event.getY(); dragging = true; return true;
                case MotionEvent.ACTION_MOVE:
                    if (dragging && !detector.isInProgress() && scale > 1f && event.getPointerCount() == 1) {
                        float dx = event.getX() - lastX, dy = event.getY() - lastY;
                        matrix.postTranslate(dx, dy); setImageMatrix(matrix);
                    }
                    lastX = event.getX(); lastY = event.getY(); return true;
                case MotionEvent.ACTION_UP: case MotionEvent.ACTION_CANCEL: dragging = false; return true;
                default: return true;
            }
        }
        @Override public boolean performClick() { super.performClick(); return true; }
    }
}
