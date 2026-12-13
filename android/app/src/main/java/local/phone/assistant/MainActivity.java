package local.phone.assistant;

import android.Manifest;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.ComponentName;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Typeface;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.provider.Settings;
import android.text.Editable;
import android.text.TextWatcher;
import android.util.Base64;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.InputMethodManager;
import android.content.Context;
import android.widget.*;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Native UI: local HTTP is a service protocol, no browser or WebView is involved. */
public class MainActivity extends Activity {
    private static final int INK = Color.rgb(31,49,60), ACCENT = Color.rgb(32,91,125), BACKGROUND = Color.rgb(243,246,250);
    private static final String LIVE = "/data/data/com.termux/files/home/";
    private static final String[] LANG_CODES = {"auto","zh","en","ja","ru","de","fr","es","tr","ko","el","he","pl","cs","pt","fa","it","ar","la"};
    private static final String[] LANG_NAMES = {"自动：中文译英文，其他译中文","中文","英文","日文","俄文","德文","法文","西班牙文","土耳其文","韩文","希腊文","希伯来语","波兰语","捷克语","葡萄牙语","波斯语","意大利语","阿拉伯语","拉丁语"};
    private final Handler handler = new Handler();
    private final ExecutorService network = Executors.newSingleThreadExecutor();
    private final ExecutorService controls = Executors.newSingleThreadExecutor();
    private final Map<String,String> drafts = new HashMap<>();
    private final LinearLayout[] pages = new LinearLayout[4], feeds = new LinearLayout[3];
    private final ScrollView[] scrolls = new ScrollView[4];
    private final Button[] tabs = new Button[4];
    private LinearLayout body;
    private TextView connection, wakeState, notice, cameraState, libraryState, playerState;
    private EditText input, query, artist, album, genre, year, format, portField, projectField, configField, linuxField;
    private CheckBox linux;
    private Spinner language, sourceLanguage, rotation, layout;
    private EditText translationText;
    private CameraPreview preview;
    private Button record, recordMusic;
    private ApiClient api;
    private boolean destroyed, resumed, polling, cameraWanted;
    private int selectedTab;
    private byte[] captured;
    private JSONObject lastStatus;
    private String lastSignature = "", shotAction = "photo";
    private final Runnable pollLoop = new Runnable() { @Override public void run() { if (resumed && !destroyed) { poll(); handler.postDelayed(this,2500); } } };
    interface Response { void received(JSONObject result); }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        api = new ApiClient(getPreferences(0).getInt("port",8765));
        getWindow().setStatusBarColor(INK); getWindow().setNavigationBarColor(INK);
        LinearLayout root = column(); root.setBackgroundColor(BACKGROUND);
        LinearLayout header = column(); header.setPadding(dp(18),dp(12),dp(18),dp(10)); header.setBackgroundColor(INK);
        TextView title = text("小荣 · 本地助手",22); title.setTextColor(Color.WHITE); title.setTypeface(null,Typeface.BOLD); header.addView(title);
        connection = text("连接本机后台…",14); connection.setTextColor(Color.rgb(195,220,235)); header.addView(connection); root.addView(header);
        notice = text("",14); notice.setPadding(dp(16),dp(5),dp(16),dp(5)); notice.setTextColor(ACCENT); root.addView(notice);
        body = column(); root.addView(body,new LinearLayout.LayoutParams(-1,0,1));
        for (int i=0;i<4;i++) {
            pages[i] = column(); pages[i].setPadding(dp(16),dp(12),dp(16),dp(18));
            scrolls[i] = new ScrollView(this); scrolls[i].setFillViewport(true); scrolls[i].addView(pages[i]);
        }
        makeChat(); makeMusic(); makeCamera(); makeSettings();
        LinearLayout navigation = row(); navigation.setBackgroundColor(Color.WHITE);
        String[] names={"对话","音乐","镜头","设置"};
        for (int i=0;i<4;i++) { final int index=i; tabs[i]=button(names[i],v -> showTab(index)); navigation.addView(tabs[i],new LinearLayout.LayoutParams(0,dp(56),1)); }
        root.addView(navigation); setContentView(root); showTab(0);
    }
    private int dp(int value) { return (int)(value*getResources().getDisplayMetrics().density+0.5f); }
    private LinearLayout column() { LinearLayout box=new LinearLayout(this);box.setOrientation(LinearLayout.VERTICAL);return box; }
    private LinearLayout row() { LinearLayout box=new LinearLayout(this);box.setOrientation(LinearLayout.HORIZONTAL);box.setGravity(Gravity.CENTER_VERTICAL);return box; }
    private TextView text(String value,int size) { TextView view=new TextView(this);view.setText(value);view.setTextSize(size);view.setTextColor(INK);view.setPadding(0,dp(4),0,dp(4));return view; }
    private void heading(LinearLayout parent,String value) { TextView view=text(value,21);view.setTypeface(null,Typeface.BOLD);parent.addView(view); }
    private void hint(LinearLayout parent,String value) { TextView view=text(value,14);view.setTextColor(Color.rgb(88,109,124));parent.addView(view); }
    private Button button(String value,View.OnClickListener listener) { Button button=new Button(this);button.setText(value);button.setTextSize(15);button.setAllCaps(false);button.setMinHeight(dp(48));button.setOnClickListener(listener);return button; }
    private void buttons(LinearLayout parent,String[] labels,View.OnClickListener... actions) {
        LinearLayout row=row(); for(int i=0;i<labels.length;i++)row.addView(button(labels[i],actions[i]),new LinearLayout.LayoutParams(0,-2,1));parent.addView(row);
    }
    private EditText field(LinearLayout parent,String hint,boolean multiline) {
        EditText field=new EditText(this);field.setTextSize(16);field.setHint(hint);field.setSingleLine(!multiline);field.setTextColor(INK);
        if(multiline){field.setMinLines(2);field.setMaxLines(5);field.setGravity(Gravity.TOP);}
        parent.addView(field,new LinearLayout.LayoutParams(-1,-2));return field;
    }
    private Spinner spinner(LinearLayout parent,String title,String[] entries) {
        parent.addView(text(title,14));Spinner spinner=new Spinner(this);
        ArrayAdapter<String> adapter=new ArrayAdapter<>(this,android.R.layout.simple_spinner_item,entries);adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        spinner.setAdapter(adapter);parent.addView(spinner,new LinearLayout.LayoutParams(-1,dp(48)));return spinner;
    }
    private static JSONObject json(Object... pairs) {
        JSONObject object=new JSONObject();try{for(int i=0;i<pairs.length;i+=2)object.put((String)pairs[i],pairs[i+1]);}catch(Exception error){throw new IllegalArgumentException(error);}return object;
    }
    private void makeChat() {
        LinearLayout page=pages[0];heading(page,"和小荣聊一聊");
        wakeState=text("正在读取唤醒状态",15);page.addView(wakeState);
        buttons(page,new String[]{"开启唤醒","停止监听"},v->post("api/wake",json("enabled",true)),v->post("api/wake",json("enabled",false)));
        page.addView(button("文件朗读 / 继续阅读",v->startActivity(new Intent(this,ReaderActivity.class).putExtra("port",getPreferences(0).getInt("port",8765)))));
        input=field(page,"输入问题或指令",true);
        buttons(page,new String[]{"发送","清空对话"},v->{String value=input.getText().toString().trim();if(!value.isEmpty()){command(value,"text");input.setText("");hideKeyboard();}},v->command("清空对话","text"));
        record=button("● 录音对话（6秒）",v->command("","voice"));page.addView(record);
        hint(page,"说“小荣小荣”唤醒后，等待录制指令提示再说话。录音识别期间需要等待。也可直接点击录音按钮。");
        feeds[0]=column();page.addView(feeds[0]);
    }
    private void makeMusic() {
        LinearLayout page=pages[1];heading(page,"我的音乐");
        playerState=text("正在读取播放状态",15);page.addView(playerState);
        buttons(page,new String[]{"上一首","暂停","继续"},v->command("上一首","text"),v->command("暂停","text"),v->command("继续播放","text"));
        buttons(page,new String[]{"下一首","停止","刷新"},v->command("下一首","text"),v->command("停止音乐","text"),v->refreshMusic());
        query=field(page,"曲名、歌手、专辑、歌词或描述",false);
        buttons(page,new String[]{"搜索曲库","更新媒体库"},v->searchMusic(),v->post("api/music/scan",json()));
        recordMusic=button("● 语音找歌 / 说出曲目编号",v->command("","voice_music"));page.addView(recordMusic);
        libraryState=text("",14);page.addView(libraryState);
        LinearLayout filters=column();filters.setVisibility(View.GONE);
        page.addView(button("展开 / 收起高级检索",v->filters.setVisibility(filters.getVisibility()==View.VISIBLE?View.GONE:View.VISIBLE)));
        artist=field(filters,"歌手",false);album=field(filters,"专辑",false);genre=field(filters,"流派",false);year=field(filters,"年份",false);format=field(filters,"格式，如 mp3",false);
        buttons(filters,new String[]{"清理相同副本","恢复上次清理"},v->confirm("将完全相同的音乐副本移至可恢复目录？",()->command("清理重复音乐","text")),v->command("恢复重复音乐","text"));page.addView(filters);
        feeds[1]=column();page.addView(feeds[1]);
    }
    private void makeCamera() {
        LinearLayout page=pages[2];heading(page,"看见，再拍照");
        language=spinner(page,"翻译目标",LANG_NAMES);language.setSelection(getPreferences(0).getInt("language",0));
        language.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener(){public void onItemSelected(AdapterView<?> p,View v,int position,long id){getPreferences(0).edit().putInt("language",position).apply();lastSignature="";}public void onNothingSelected(AdapterView<?> p){}});
        cameraState=text("点击开启取景，对准目标后拍照",15);page.addView(cameraState);
        preview=new CameraPreview(this,new CameraPreview.Listener(){
            public void message(String value){cameraState.setText(value);}
            public void captured(byte[] jpeg){captured=jpeg;cameraState.setText("照片已拍好，可保存、读字或翻译");upload(shotAction);}
        });
        android.widget.FrameLayout frame=new android.widget.FrameLayout(this);frame.setBackgroundColor(Color.BLACK);
        frame.addView(preview,new android.widget.FrameLayout.LayoutParams(-1,-1,Gravity.CENTER));page.addView(frame,new LinearLayout.LayoutParams(-1,dp(Math.min(300,Math.max(180,(int)(getResources().getDisplayMetrics().heightPixels/getResources().getDisplayMetrics().density*.32))))));
        buttons(page,new String[]{"开启取景","切换镜头","关闭"},v->startCamera(),v->{cameraWanted=true;preview.switchLens();startCamera();},v->{cameraWanted=false;preview.stop();cameraState.setText("取景已关闭");});
        buttons(page,new String[]{"拍照","拍照读字","拍照翻译"},v->take("photo"),v->take("ocr"),v->take("translate"));
        page.addView(button("拍照外文译中文",v->take("translate_zh")));
        page.addView(button("拍照辨物：名称和简介",v->take("describe")));
        page.addView(button("重试提交刚拍的照片",v->{if(captured==null)toast("还没有拍照");else upload(shotAction);}));
        LinearLayout options=column();options.setVisibility(View.GONE);
        page.addView(button("识别选项",v->options.setVisibility(options.getVisibility()==View.VISIBLE?View.GONE:View.VISIBLE)));
        String[] sources=LANG_NAMES.clone();sources[0]="自动（照片使用默认OCR语言）";
        sourceLanguage=spinner(options,"原文语言 / 照片OCR语言",sources);
        sourceLanguage.setSelection(getPreferences(0).getInt("source_language",0));
        sourceLanguage.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener(){public void onItemSelected(AdapterView<?> p,View v,int position,long id){getPreferences(0).edit().putInt("source_language",position).apply();}public void onNothingSelected(AdapterView<?> p){}});
        rotation=spinner(options,"识别前旋转",new String[]{"不旋转","顺时针90度","180度","逆时针90度"});
        layout=spinner(options,"文字版面",new String[]{"自动版面","整块文本","分散文字"});
        options.addView(button("检查OCR环境",v->request("api/capabilities",null,result->{JSONObject ocr=result.optJSONObject("ocr");toast(ocr==null?result.toString():ocr.toString());})));page.addView(options);
        LinearLayout textTranslation=column();textTranslation.setVisibility(View.GONE);
        page.addView(button("文字翻译 / 外文译中文",v->textTranslation.setVisibility(textTranslation.getVisibility()==View.VISIBLE?View.GONE:View.VISIBLE)));
        translationText=field(textTranslation,"输入或粘贴待翻译文字（最多4000字）",true);
        translationText.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(4000)});
        buttons(textTranslation,new String[]{"译为所选语言","外文译中文"},v->translateText(translationText.getText().toString(),false),v->translateText(translationText.getText().toString(),true));page.addView(textTranslation);
        hint(page,"外文译中文固定输出中文。外文照片请在识别选项中选择原文语言，并安装对应OCR语言包；文字输入可自动识别原文语言。");
        feeds[2]=column();page.addView(feeds[2]);
    }
    private void makeSettings() {
        LinearLayout page=pages[3];heading(page,"后台与设置");
        hint(page,"App负责界面和取景；模型、曲库、语音识别及播报继续使用手机现有Termux后台。");
        buttons(page,new String[]{"启动后台","重启后台"},v->launch("start"),v->launch("restart"));
        buttons(page,new String[]{"停止后台","检测连接"},v->confirm("停止后台与语音唤醒？",()->post("api/shutdown",json())),v->poll());
        page.addView(button("打开Termux",v->openTermux()));
        portField=field(page,"后台端口",false);portField.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);portField.setText(String.valueOf(getPreferences(0).getInt("port",8765)));
        projectField=field(page,"Termux项目绝对路径",true);projectField.setText(getPreferences(0).getString("project",LIVE+"phone-assistant"));
        configField=field(page,"配置文件绝对路径",true);configField.setText(getPreferences(0).getString("config",LIVE+".phone-assistant/config.json"));
        linux=new CheckBox(this);linux.setText("使用Linux Deploy（root）");linux.setChecked(getPreferences(0).getBoolean("linux",false));page.addView(linux);
        linuxField=field(page,"Linux根目录挂载路径",false);linuxField.setText(getPreferences(0).getString("chroot",""));
        page.addView(button("保存设置",v->saveSettings()));
        page.addView(button("授权Termux运行命令",v->requestTermuxPermission()));
        page.addView(button("Android应用权限设置",v->startActivity(new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,Uri.parse("package:"+getPackageName())))));
        page.addView(button("备用网页界面",v->{try{startActivity(new Intent(Intent.ACTION_VIEW,Uri.parse(api.base())));}catch(Exception error){toast(error.getMessage());}}));
        hint(page,"默认端口8765，请按实际配置修改。启动后台需Termux允许外部应用运行命令。App不重复下载模型或扫描曲库。");
    }
    private void showTab(int index) {
        if(selectedTab==2 && index!=2){preview.stop();cameraWanted=false;}
        selectedTab=index;body.removeAllViews();body.addView(scrolls[index],new LinearLayout.LayoutParams(-1,-1));
        for(int i=0;i<tabs.length;i++){if(tabs[i]!=null){tabs[i].setTextColor(i==index?ACCENT:INK);tabs[i].setTypeface(null,i==index?Typeface.BOLD:Typeface.NORMAL);}}
        if(lastStatus!=null)render(lastStatus,true);
    }
    private void toast(String value){if(!destroyed){notice.setText(value==null?"操作失败":value);Toast.makeText(this,value==null?"操作失败":value,Toast.LENGTH_LONG).show();}}
    private void confirm(String value,Runnable action){new AlertDialog.Builder(this).setMessage(value).setNegativeButton("取消",null).setPositiveButton("确定",(dialog,which)->action.run()).show();}
    private void hideKeyboard(){((InputMethodManager)getSystemService(Context.INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(input.getWindowToken(),0);input.clearFocus();}
    private void request(String path,JSONObject data,Response callback) { request(path,data,callback,false); }
    private void request(String path,JSONObject data,Response callback,boolean quiet) {
        if(destroyed)return;
        network.execute(()->{
            try{JSONObject result=api.request(path,data);handler.post(()->{if(!destroyed)callback.received(result);});}
            catch(Exception error){if(!quiet)handler.post(()->toast("操作失败："+error.getMessage()));}
        });
    }
    private void post(String path,JSONObject data){request(path,data,result->{notice.setText(result.has("id")?"已提交，结果显示在当前功能的任务列表":"操作已完成");poll();});}
    private void command(String value,String mode){post("api/command",json("text",value,"mode",mode));}
    private void searchMusic(){JSONObject filters=new JSONObject();EditText[] fields={artist,album,genre,year,format};String[] names={"artist","album","genre","year","format"};try{for(int i=0;i<fields.length;i++){String value=fields[i].getText().toString().trim();if(!value.isEmpty())filters.put(names[i],value);}}catch(Exception ignored){}post("api/music/search",json("query",query.getText().toString(),"filters",filters));}
    private void poll(){
        if(destroyed||polling)return;polling=true;
        network.execute(()->{
            try{JSONObject result=api.request("api/status",null);handler.post(()->{polling=false;if(!destroyed){connection.setText("本机后台在线 · "+(result.isNull("current_task")?"待命":"正在处理"));lastStatus=result;render(result,false);}});}
            catch(Exception error){handler.post(()->{polling=false;if(!destroyed)connection.setText("后台未连接 · 请在设置中启动或检查端口");});}
        });
        if(selectedTab==1)refreshMusic();
    }
    private void refreshMusic(){
        request("api/music/info",null,result->libraryState.setText("媒体库 "+result.optInt("count")+" 首 · "+result.optString("root")),true);
        request("api/music/queue",null,result->{String path=result.optString("path","");playerState.setText(path.isEmpty()?"当前没有播放":(result.optBoolean("paused")?"已暂停 · ":"正在播放 · ")+path.substring(path.lastIndexOf('/')+1));},true);
    }
    private String phase(String value){
        switch(value){case "recording_wake":return "正在录制唤醒词";case "recording_command":return "请说指令，正在录音";case "recognizing_wake":return "识别唤醒词中，暂未收音";case "recognizing_command":return "识别指令中，暂未收音";case "preparing_wake":return "准备监听唤醒词";case "preparing_command":return "准备录制指令";case "music_paused_listener":return "音乐播放中，暂停监听";case "reading_paused_listener":return "文件朗读中，暂停唤醒采音";case "busy":return "正在处理任务";case "error":return "监听异常";default:return value;}
    }
    private void render(JSONObject state,boolean force){
        JSONObject wake=state.optJSONObject("wake");if(wake!=null)wakeState.setText((wake.optBoolean("enabled")?"唤醒已开启 · ":"唤醒已关闭 · ")+phase(wake.optString("phase"))+(wake.optString("error").isEmpty()?"":" · "+wake.optString("error")));
        boolean busy=!state.isNull("current_task");record.setEnabled(!busy);recordMusic.setEnabled(!busy);
        JSONArray tasks=state.optJSONArray("tasks");if(tasks==null)return;
        String signature=tasks.toString();if(!force&&signature.equals(lastSignature))return;
        View focus=getCurrentFocus();if(focus instanceof EditText && focus!=input && focus!=query && selectedTab!=3)return;
        lastSignature=signature;
        for(LinearLayout feed:feeds)feed.removeAllViews();
        int[] count={0,0,0};
        for(int i=tasks.length()-1;i>=0;i--){JSONObject task=tasks.optJSONObject(i);if(task==null)continue;
            String mode=task.optString("mode"),value=task.optString("text");
            boolean image=mode.equals("camera")||mode.equals("translate_text")||task.has("image")||task.has("original")||value.startsWith("拍照")||value.equals("读字");
            boolean music=task.has("music_candidates")||mode.equals("voice_music")||mode.equals("library")||mode.equals("music_retry")||value.contains("音乐")||value.startsWith("@music-");
            if(count[0]++<8)addTask(feeds[0],task);
            if(music&&count[1]++<8)addTask(feeds[1],task);
            if(image&&count[2]++<5)addTask(feeds[2],task);
        }
    }
    private void addTask(LinearLayout parent,JSONObject task){
        String id=task.optString("id"),state=task.optString("state");
        LinearLayout card=column();card.setPadding(dp(12),dp(12),dp(12),dp(12));card.setBackgroundColor(Color.WHITE);
        LinearLayout.LayoutParams space=new LinearLayout.LayoutParams(-1,-2);space.topMargin=dp(12);parent.addView(card,space);
        String status=state.equals("succeeded")?"已完成":state.equals("failed")?"失败":state.equals("cancelled")?"已取消":state.equals("running")?"执行中":"排队中";
        card.addView(text(status+" · "+task.optString("text","语音输入"),14));
        String result=task.optString("result"),error=task.optString("error"),warning=task.optString("warning");
        if(!result.isEmpty()){TextView answer=text(result,18);answer.setTextIsSelectable(true);answer.setTextDirection(View.TEXT_DIRECTION_FIRST_STRONG);card.addView(answer);}
        if(!error.isEmpty())card.addView(text("失败："+error,16));if(!warning.isEmpty())hint(card,warning);
        JSONArray candidates=task.optJSONArray("music_candidates");
        if(candidates!=null){
            hint(card,"命中 "+task.optInt("music_total",candidates.length())+" 首，显示最多10首；可点击或说出编号选择。");
            card.addView(button("播放列表全部",v->post("api/music/select",json("source",id,"choice","all"))));
            for(int i=0;i<Math.min(10,candidates.length());i++){JSONObject item=candidates.optJSONObject(i);if(item==null)continue;final String number=String.valueOf(i+1);
                card.addView(button(number+". "+item.optString("title")+" · "+item.optString("artist"),v->post("api/music/select",json("source",id,"choice",number))));
                card.addView(button("设置检索别名",v->{EditText aliases=new EditText(this);aliases.setText(item.optString("aliases"));new AlertDialog.Builder(this).setTitle("多个别名用 | 分隔").setView(aliases).setNegativeButton("取消",null).setPositiveButton("保存",(dialog,which)->post("api/music/alias",json("source",id,"track_id",item.optString("id"),"aliases",aliases.getText().toString()))).show();}));
            }
        }
        String original=task.optString("original");
        if(!original.isEmpty()){
            hint(card,"识别原文（可修改后再翻译）");EditText editor=field(card,"待翻译原文",true);editor.setText(drafts.containsKey(id)?drafts.get(id):original);
            editor.setTextDirection(View.TEXT_DIRECTION_FIRST_STRONG);
            editor.addTextChangedListener(new TextWatcher(){public void beforeTextChanged(CharSequence s,int start,int count,int after){}public void onTextChanged(CharSequence s,int start,int before,int count){drafts.put(id,s.toString());}public void afterTextChanged(Editable e){}});
            card.addView(button("翻译原文 · "+LANG_NAMES[language.getSelectedItemPosition()],v->{editor.clearFocus();translateText(editor.getText().toString(),false);}));
            card.addView(button("原文外文译中文",v->{editor.clearFocus();translateText(editor.getText().toString(),true);}));
        }
        if(task.has("image")){
            card.addView(button("查看照片",v->showImage(task.optString("image"))));
            buttons(card,new String[]{"读这张照片","翻译这张照片"},v->photoAction("ocr",id),v->photoAction("translate",id));
            card.addView(button("这张照片外文译中文",v->photoAction("translate_zh",id)));
            card.addView(button("识别这张照片的物品",v->photoAction("describe",id)));
        }
        if(modeIsVoice(task))card.addView(button("完整窗口重新找歌（较慢）",v->post("api/music/retry",json("source",id))));
        if(state.equals("running")||state.equals("queued"))card.addView(button("取消任务",v->post("api/cancel",json("task_id",id))));
    }
    private boolean modeIsVoice(JSONObject task){String mode=task.optString("mode");return mode.equals("voice")||mode.equals("voice_music")||mode.equals("music_retry");}
    private void showImage(String path){
        network.execute(()->{try{byte[] bytes=api.image(path);BitmapFactory.Options options=new BitmapFactory.Options();options.inSampleSize=2;Bitmap bitmap=BitmapFactory.decodeByteArray(bytes,0,bytes.length,options);if(bitmap==null)throw new Exception("照片无法解码");handler.post(()->{if(destroyed){bitmap.recycle();return;}ImageView image=new ImageView(this);image.setImageBitmap(bitmap);image.setAdjustViewBounds(true);AlertDialog dialog=new AlertDialog.Builder(this).setTitle("拍摄照片").setView(image).setPositiveButton("关闭",null).create();dialog.setOnDismissListener(d->{image.setImageDrawable(null);bitmap.recycle();});dialog.show();});}catch(Exception error){handler.post(()->toast(error.getMessage()));}});
    }
    private String source(){int index=sourceLanguage.getSelectedItemPosition();return LANG_CODES[index<0?0:index];}
    private void translateText(String value,boolean reverse){post("api/translate",json("text",value,"target_language",reverse?"zh":target(),"source_language",source()));}
    private String target(){int position=language.getSelectedItemPosition();return LANG_CODES[position<0?0:position];}
    private JSONObject imageOptions(String action){return json("action",action.equals("translate_zh")?"translate":action,"target_language",action.equals("translate_zh")?"zh":target(),"source_language",source(),"rotation",rotation.getSelectedItemPosition()*90,"psm",new int[]{3,6,11}[layout.getSelectedItemPosition()]);}
    private void photoAction(String action,String source){JSONObject options=imageOptions(action);try{options.put("source_image",source);}catch(Exception ignored){}post("api/camera/action",options);}
    private void startCamera(){
        cameraWanted=true;
        if(Build.VERSION.SDK_INT>=23 && checkSelfPermission(Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED){requestPermissions(new String[]{Manifest.permission.CAMERA},2);return;}
        preview.start();
    }
    private void take(String action){if(preview.isTaking()){toast("正在处理照片，请稍候");return;}shotAction=action;if(!cameraWanted){startCamera();cameraState.setText("请先查看取景画面，再点击拍照");return;}preview.capture();}
    private void upload(String action){if(captured==null)return;if(captured.length>6*1024*1024){toast("照片超过6MB，请重拍");return;}JSONObject options=imageOptions(action);try{options.put("image",Base64.encodeToString(captured,Base64.NO_WRAP));}catch(Exception ignored){}post("api/camera/upload",options);}
    private boolean saveSettings(){
        try{int port=Integer.parseInt(portField.getText().toString().trim());String project=projectField.getText().toString().trim(),config=configField.getText().toString().trim();if(!project.startsWith("/")||!config.startsWith("/"))throw new Exception("项目和配置须为绝对路径");api.setPort(port);getPreferences(0).edit().putInt("port",port).putString("project",project).putString("config",config).putBoolean("linux",linux.isChecked()).putString("chroot",linuxField.getText().toString().trim()).apply();notice.setText("设置已保存");return true;}catch(Exception error){toast("设置无效："+error.getMessage());return false;}
    }
    private String quote(String value){return "'"+value.replace("'","'\\''")+"'";}
    private void launch(String action){
        if(!saveSettings())return;
        final String shell="export ASSISTANT_CONFIG="+quote(configField.getText().toString().trim())+"; exec bash "+quote(projectField.getText().toString().trim()+"/scripts/service.sh")+" "+action;
        if(linux.isChecked()){
            String mount=linuxField.getText().toString().trim();if(!mount.matches("/[a-zA-Z0-9_./-]+")||mount.contains("..")){toast("Linux挂载目录无效");return;}
            controls.execute(()->{try{Process process=new ProcessBuilder("su","-c","chroot "+quote(mount)+" /bin/bash -lc "+quote(shell)).redirectErrorStream(true).start();handler.postDelayed(process::destroy,30000);try(java.io.InputStream stream=process.getInputStream()){byte[] buffer=new byte[4096];while(stream.read(buffer)!=-1){}}int code=process.waitFor();handler.post(()->toast(code==0?"Linux启动命令完成":"Linux启动失败，请检查后台日志"));}catch(Exception error){handler.post(()->toast(error.getMessage()));}});
        }else{
            if(Build.VERSION.SDK_INT>=23&&checkSelfPermission("com.termux.permission.RUN_COMMAND")!=PackageManager.PERMISSION_GRANTED){requestTermuxPermission();toast("请授权后再次点击启动");return;}
            Intent intent=new Intent("com.termux.RUN_COMMAND");intent.setComponent(new ComponentName("com.termux","com.termux.app.RunCommandService"));intent.putExtra("com.termux.RUN_COMMAND_PATH","/data/data/com.termux/files/usr/bin/bash");intent.putExtra("com.termux.RUN_COMMAND_ARGUMENTS",new String[]{"-lc",shell});intent.putExtra("com.termux.RUN_COMMAND_BACKGROUND",true);
            try{if(startService(intent)==null)throw new Exception("未找到Termux命令服务");notice.setText("已发送后台"+(action.equals("restart")?"重启":"启动")+"请求，等待连接");}catch(Exception error){toast("启动失败："+error.getMessage()+"；请在Termux启动后台");}
        }
        for(int delay:new int[]{1500,4000,9000,16000})handler.postDelayed(this::poll,delay);
    }
    private void requestTermuxPermission(){if(Build.VERSION.SDK_INT>=23){requestPermissions(new String[]{"com.termux.permission.RUN_COMMAND"},1);}else{toast("请在Android权限设置授予Termux运行命令权限");}}
    private void openTermux(){Intent intent=getPackageManager().getLaunchIntentForPackage("com.termux");if(intent==null)toast("尚未安装Termux");else startActivity(intent);}
    @Override public void onRequestPermissionsResult(int code,String[] permissions,int[] results){super.onRequestPermissionsResult(code,permissions,results);if(code==2){if(results.length>0&&results[0]==PackageManager.PERMISSION_GRANTED){if(resumed&&selectedTab==2&&cameraWanted)preview.start();}else{cameraWanted=false;cameraState.setText("未开启相机，可在应用权限设置中允许");}}}
    @Override protected void onResume(){super.onResume();resumed=true;handler.removeCallbacks(pollLoop);handler.post(pollLoop);if(cameraWanted&&selectedTab==2)startCamera();}
    @Override protected void onPause(){resumed=false;handler.removeCallbacks(pollLoop);if(preview!=null)preview.stop();super.onPause();}
    @Override public void onBackPressed(){if(selectedTab!=0){showTab(0);return;}super.onBackPressed();}
    @Override protected void onDestroy(){destroyed=true;handler.removeCallbacksAndMessages(null);if(preview!=null)preview.stop();network.shutdownNow();controls.shutdownNow();captured=null;super.onDestroy();}
}
