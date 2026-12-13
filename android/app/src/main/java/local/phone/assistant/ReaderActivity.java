package local.phone.assistant;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.graphics.Color;
import android.net.Uri;
import android.media.AudioManager;
import android.media.AudioAttributes;
import android.os.Bundle;
import android.os.Handler;
import android.provider.OpenableColumns;
import android.speech.tts.TextToSpeech;
import android.speech.tts.UtteranceProgressListener;
import android.text.SpannableString;
import android.text.style.BackgroundColorSpan;
import android.view.View;
import android.widget.*;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** Verbatim TTS playback. Positions use UTF-16 offsets, matching Android's TTS callbacks. */
public class ReaderActivity extends Activity {
    private final Handler handler=new Handler();
    private final ExecutorService io=Executors.newSingleThreadExecutor();
    private ApiClient api;
    private TextToSpeech tts;
    private AudioManager audio;
    private final AudioManager.OnAudioFocusChangeListener focus=change->{if(change<0)handler.post(()->pause("音频被其他应用占用，已暂停并保存"));};
    private SharedPreferences saved;
    private LinearLayout books;
    private TextView status,heading,progress,content;
    private Spinner style,voiceLanguage;
    private CheckBox characterMode;
    private JSONObject book;
    private JSONArray parts=new JSONArray();
    private int position,offset,spokenOffset,spokenLength,serial,epoch;
    private String activeUtterance="",text="",section="";
    private boolean ready,playing,starting,destroyed,resumed,loading;
    private long lastSaved;
    private static final String[] STYLES={"normal","lively","deep","story"};
    private static final float[] RATES={1f,1.12f,.85f,.9f},PITCHES={1f,1.15f,.75f,1f};
    private static final String[] LOCALES={"zh-CN","en-US","ja-JP","ru-RU","de-DE","fr-FR","es-ES","tr-TR","ko-KR","el-GR","he-IL","pl-PL","cs-CZ","pt-PT","fa-IR","it-IT","ar","la"};
    private final Runnable heartbeat=new Runnable(){public void run(){if(playing&&!destroyed){lease(true,()->{});handler.postDelayed(this,5000);}}};
    interface Result{void done(JSONObject value);}
    @Override public void onCreate(Bundle state){
        super.onCreate(state);api=new ApiClient(getIntent().getIntExtra("port",18765));saved=getSharedPreferences("reading",0);
        LinearLayout root=column();root.setPadding(dp(16),dp(14),dp(16),dp(24));root.setBackgroundColor(Color.rgb(243,246,250));
        ScrollView scroll=new ScrollView(this);scroll.addView(root);setContentView(scroll);
        root.addView(button("返回助手",v->finish()));heading=label("文件朗读",23);root.addView(heading);
        status=label("选择TXT、PDF、EPUB、DOC或DOCX，按原文顺序朗读",15);root.addView(status);
        root.addView(button("选择文件",v->chooseFile()));
        LinearLayout playback=new LinearLayout(this);
        playback.addView(button("开始 / 继续朗读",v->play()),new LinearLayout.LayoutParams(0,-2,1));
        playback.addView(button("暂停并保存",v->pause("已暂停，进度已保存")),new LinearLayout.LayoutParams(0,-2,1));root.addView(playback);
        LinearLayout speechSettings=column();speechSettings.setVisibility(View.GONE);
        root.addView(button("朗读风格与语言",v->speechSettings.setVisibility(speechSettings.getVisibility()==View.VISIBLE?View.GONE:View.VISIBLE)));root.addView(speechSettings);
        style=spinner(speechSettings,"朗读风格",new String[]{"标准","活泼","深沉","讲故事"});
        voiceLanguage=spinner(speechSettings,"朗读语言（需已安装对应语音）",new String[]{"中文","英语","日语","俄语","德语","法语","西班牙语","土耳其语","韩语","希腊语","希伯来语","波兰语","捷克语","葡萄牙语","波斯语","意大利语","阿拉伯语","拉丁语"});
        voiceLanguage.setSelection(saved.getInt("language",0));
        characterMode=new CheckBox(this);characterMode.setText("逐字朗读（关闭则连贯朗读原文）");characterMode.setChecked(saved.getBoolean("characters",false));speechSettings.addView(characterMode);
        speechSettings.addView(label("风格通过语速和音调调整；实际音色由系统TTS决定。离开本页会暂停并保存进度。",14));
        LinearLayout navigation=new LinearLayout(this);
        navigation.addView(button("上一段",v->move(-1)),new LinearLayout.LayoutParams(0,-2,1));navigation.addView(button("下一段",v->move(1)),new LinearLayout.LayoutParams(0,-2,1));root.addView(navigation);
        root.addView(button("转到指定段落",v->jump()));
        progress=label("尚未打开文件",15);root.addView(progress);content=label("",20);content.setTextIsSelectable(true);content.setTextDirection(View.TEXT_DIRECTION_FIRST_STRONG);root.addView(content);
        root.addView(button("系统语音设置 / 安装语音",v->{pause("已暂停");try{startActivity(new Intent("com.android.settings.TTS_SETTINGS"));}catch(Exception error){try{startActivity(new Intent(TextToSpeech.Engine.ACTION_INSTALL_TTS_DATA));}catch(Exception ignored){status.setText("请从Android系统设置安装TTS语音数据");}}}));
        root.addView(button("刷新书架",v->loadBooks()));books=column();root.addView(books);
        style.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onItemSelected(AdapterView<?> p,View v,int index,long id){if(playing)pause("风格已改变，请继续朗读");persist(false);}public void onNothingSelected(AdapterView<?> p){}});
        voiceLanguage.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener(){public void onItemSelected(AdapterView<?> p,View v,int index,long id){if(playing)pause("语言已改变，请继续朗读");saved.edit().putInt("language",index).apply();}public void onNothingSelected(AdapterView<?> p){}});
        characterMode.setOnCheckedChangeListener((button,checked)->{if(playing)pause("模式已改变，请继续朗读");saved.edit().putBoolean("characters",checked).apply();});
        tts=new TextToSpeech(this,result->{ready=result==TextToSpeech.SUCCESS;if(!ready)status.setText("语音引擎初始化失败，请在系统设置安装语音数据");});
        audio=(AudioManager)getSystemService(AUDIO_SERVICE);
        tts.setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build());
        tts.setOnUtteranceProgressListener(new UtteranceProgressListener(){
            public void onStart(String id){}
            public void onDone(String id){handler.post(()->completed(id));}
            public void onError(String id){handler.post(()->{if(id.equals(activeUtterance))pause("朗读失败，请检查系统TTS语音包");});}
            @Override public void onRangeStart(String id,int start,int end,int frame){handler.post(()->{
                if(!playing||!id.equals(activeUtterance))return;
                offset=spokenOffset+start;showText(offset,Math.min(text.length(),spokenOffset+end));
                if(System.currentTimeMillis()-lastSaved>1000)persist(false);
            });}
        });loadBooks();
    }
    private int dp(int value){return (int)(value*getResources().getDisplayMetrics().density+.5f);}
    private LinearLayout column(){LinearLayout box=new LinearLayout(this);box.setOrientation(LinearLayout.VERTICAL);return box;}
    private TextView label(String value,int size){TextView view=new TextView(this);view.setText(value);view.setTextSize(size);view.setTextColor(Color.rgb(31,49,60));view.setPadding(0,dp(7),0,dp(7));return view;}
    private Button button(String value,View.OnClickListener listener){Button button=new Button(this);button.setText(value);button.setTextSize(16);button.setAllCaps(false);button.setMinHeight(dp(48));button.setOnClickListener(listener);return button;}
    private Spinner spinner(LinearLayout box,String title,String[] choices){box.addView(label(title,14));Spinner view=new Spinner(this);ArrayAdapter<String> adapter=new ArrayAdapter<>(this,android.R.layout.simple_spinner_item,choices);adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);view.setAdapter(adapter);box.addView(view,new LinearLayout.LayoutParams(-1,dp(48)));return view;}
    private JSONObject json(Object... pairs){JSONObject value=new JSONObject();try{for(int i=0;i<pairs.length;i+=2)value.put((String)pairs[i],pairs[i+1]);}catch(Exception error){throw new IllegalArgumentException(error);}return value;}
    private void request(String path,JSONObject value,Result callback){if(destroyed)return;io.execute(()->{try{JSONObject result=api.request(path,value);handler.post(()->{if(!destroyed)callback.done(result);});}catch(Exception error){handler.post(()->{if(!destroyed){loading=false;pause("操作失败："+error.getMessage());}});}});}
    private void chooseFile(){pause("选择文件中");Intent intent=new Intent(Intent.ACTION_OPEN_DOCUMENT);intent.addCategory(Intent.CATEGORY_OPENABLE);intent.setType("*/*");intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);startActivityForResult(intent,100);}
    @Override protected void onActivityResult(int request,int result,Intent data){super.onActivityResult(request,result,data);if(request==100&&result==RESULT_OK&&data!=null&&data.getData()!=null)importFile(data.getData());}
    private void importFile(Uri uri){
        status.setText("正在导入和解析文件，请稍候…");loading=true;
        io.execute(()->{File local=null;try{
            String name="";try(Cursor cursor=getContentResolver().query(uri,new String[]{OpenableColumns.DISPLAY_NAME},null,null,null)){if(cursor!=null&&cursor.moveToFirst())name=cursor.getString(0);}
            if(!name.toLowerCase(Locale.ROOT).matches(".*\\.(txt|pdf|epub|doc|docx)$"))throw new Exception("请选择TXT、PDF、EPUB、DOC或DOCX文件");
            local=File.createTempFile("reader-",".upload",getCacheDir());
            try(InputStream in=getContentResolver().openInputStream(uri);FileOutputStream out=new FileOutputStream(local)){
                if(in==null)throw new Exception("无法读取文件");byte[] buffer=new byte[65536];int count;long total=0;
                while((count=in.read(buffer))!=-1){total+=count;if(total>32*1024*1024)throw new Exception("文件超过32MB，请分卷导入");out.write(buffer,0,count);}
            }
            JSONObject result=api.uploadDocument(local,name);handler.post(()->{if(!destroyed){loading=false;open(result);loadBooks();}});
        }catch(Exception error){handler.post(()->{if(!destroyed){loading=false;status.setText("导入失败："+error.getMessage());}});}finally{if(local!=null)local.delete();}});
    }
    private void loadBooks(){request("api/reader/books",null,result->{
        books.removeAllViews();JSONArray list=result.optJSONArray("books");if(list==null)return;
        String last=saved.getString("last","");
        for(int i=0;i<list.length();i++){JSONObject item=list.optJSONObject(i);if(item==null)continue;String id=item.optString("id");
            books.addView(button(item.optString("title")+" · "+item.optString("format")+" · "+item.optInt("characters")+"字",v->open(item)));
            if(book==null&&id.equals(last))open(item);
        }
    });}
    private String key(){return book==null?"":book.optString("id");}
    private void open(JSONObject value){
        pause("正在打开文件…");book=value;String id=key();
        if(!value.optString("warning").isEmpty())new AlertDialog.Builder(this).setTitle("文件文字提取提示").setMessage(value.optString("warning")).setPositiveButton("知道了",null).show();
        boolean local=saved.getLong(id+"-time",0)>value.optDouble("updated")*1000;
        position=local?saved.getInt(id+"-position",0):value.optInt("position");offset=local?saved.getInt(id+"-offset",0):value.optInt("offset");
        String preset=local?saved.getString(id+"-style","normal"):value.optString("style","normal");for(int i=0;i<STYLES.length;i++)if(STYLES[i].equals(preset))style.setSelection(i);
        saved.edit().putString("last",id).apply();heading.setText(value.optString("title"));parts=new JSONArray();text="";fetchPart(false);
    }
    private void fetchPart(boolean thenPlay){
        if(book==null)return;if(position>=book.optInt("chunks")){playing=false;offset=0;content.setText("已读完全文");status.setText("已读完，进度已保存");persist(true);lease(false,()->{});return;}
        for(int i=0;i<parts.length();i++){JSONObject part=parts.optJSONObject(i);if(part!=null&&part.optInt("number")==position){usePart(part,thenPlay);return;}}
        final String expected=key();final int expectedPosition=position;loading=true;
        request("api/reader/text?id="+expected+"&start="+position+"&limit=20",null,result->{
            if(!key().equals(expected)||position!=expectedPosition)return;loading=false;parts=result.optJSONArray("parts");
            if(parts==null||parts.length()==0){pause("正文读取失败");return;}usePart(parts.optJSONObject(0),thenPlay);
        });
    }
    private void usePart(JSONObject part,boolean thenPlay){text=part.optString("text");section=part.optString("section");offset=Math.max(0,Math.min(offset,text.length()));if(offset>0&&offset<text.length()&&Character.isLowSurrogate(text.charAt(offset)))offset--;showText(offset,offset);if(thenPlay&&playing)speakPart();else status.setText("文件已就绪，点击继续朗读");}
    private void play(){
        if(book==null){status.setText("请先选择文件");return;}if(loading){status.setText("正在加载文件，请稍候");return;}if(!ready){status.setText("语音引擎尚未就绪");return;}
        if(position>=book.optInt("chunks")){status.setText("全文已读完，可转到指定段落重新朗读");return;}
        int supported=tts.setLanguage(Locale.forLanguageTag(LOCALES[voiceLanguage.getSelectedItemPosition()]));
        if(supported==TextToSpeech.LANG_MISSING_DATA||supported==TextToSpeech.LANG_NOT_SUPPORTED){status.setText("当前TTS不支持所选语言，请先安装对应语音数据");return;}
        tts.setSpeechRate(RATES[style.getSelectedItemPosition()]);tts.setPitch(PITCHES[style.getSelectedItemPosition()]);
        if(playing||starting)return;starting=true;
        final int ticket=++epoch;
        lease(true,()->{if(!resumed||ticket!=epoch){if(!starting&&!playing)lease(false,()->{});return;}starting=false;if(audio.requestAudioFocus(focus,AudioManager.STREAM_MUSIC,AudioManager.AUDIOFOCUS_GAIN)!=AudioManager.AUDIOFOCUS_REQUEST_GRANTED){lease(false,()->{});status.setText("无法取得音频播放权限，请稍后重试");return;}playing=true;handler.removeCallbacks(heartbeat);handler.postDelayed(heartbeat,5000);fetchPart(true);});
    }
    private void lease(boolean active,Runnable then){
        if(destroyed)return;request("api/reader/session",json("active",active),result->{then.run();});
    }
    private void speakPart(){
        if(!playing||destroyed)return;
        if(characterMode.isChecked())while(offset<text.length()&&Character.isWhitespace(text.codePointAt(offset)))offset+=Character.charCount(text.codePointAt(offset));
        if(offset>=text.length()){position++;offset=0;persist(true);fetchPart(true);return;}
        spokenOffset=offset;spokenLength=characterMode.isChecked()?Character.charCount(text.codePointAt(offset)):text.length()-offset;
        activeUtterance="reading-"+(++serial);String value=text.substring(offset,offset+spokenLength);
        if(tts.speak(value,TextToSpeech.QUEUE_FLUSH,new Bundle(),activeUtterance)==TextToSpeech.ERROR){pause("TTS无法朗读，请检查语音数据");return;}
        status.setText("正在朗读 · "+style.getSelectedItem());showText(offset,offset+spokenLength);
    }
    private void completed(String id){if(!playing||!id.equals(activeUtterance))return;offset=spokenOffset+spokenLength;if(offset>=text.length()){position++;offset=0;persist(true);fetchPart(true);}else{persist(false);speakPart();}}
    private void showText(int start,int end){if(book==null)return;SpannableString value=new SpannableString(text);if(start>=0&&end>start&&end<=value.length())value.setSpan(new BackgroundColorSpan(Color.rgb(255,228,143)),start,end,0);content.setText(value);progress.setText(section+" · 第"+(Math.min(position+1,book.optInt("chunks")))+" / "+book.optInt("chunks")+"段 · 段内位置"+offset);}
    private void pause(String message){epoch++;starting=false;boolean wasPlaying=playing;playing=false;activeUtterance="";handler.removeCallbacks(heartbeat);if(tts!=null)tts.stop();persist(true);if(wasPlaying){if(audio!=null)audio.abandonAudioFocus(focus);lease(false,()->{});}if(!destroyed&&status!=null)status.setText(message);}
    private void persist(boolean remote){
        if(book==null||style==null)return;String id=key(),preset=STYLES[style.getSelectedItemPosition()];lastSaved=System.currentTimeMillis();
        saved.edit().putInt(id+"-position",position).putInt(id+"-offset",offset).putString(id+"-style",preset).putLong(id+"-time",lastSaved).apply();
        if(remote&&!destroyed){JSONObject value=json("id",id,"position",position,"offset",offset,"style",preset);io.execute(()->{try{api.request("api/reader/progress",value);}catch(Exception ignored){/* Local checkpoint survives backend outages. */}});}
    }
    private void move(int delta){if(book==null)return;pause("已暂停");position=Math.max(0,Math.min(book.optInt("chunks")-1,position+delta));offset=0;persist(true);fetchPart(false);}
    private void jump(){if(book==null)return;pause("已暂停");EditText input=new EditText(this);input.setInputType(android.text.InputType.TYPE_CLASS_NUMBER);input.setHint("1 到 "+book.optInt("chunks"));new AlertDialog.Builder(this).setTitle("转到段落").setView(input).setNegativeButton("取消",null).setPositiveButton("打开",(dialog,which)->{try{int value=Integer.parseInt(input.getText().toString());if(value<1||value>book.optInt("chunks"))throw new Exception();position=value-1;offset=0;persist(true);fetchPart(false);}catch(Exception error){status.setText("段落编号无效");}}).show();}
    @Override protected void onResume(){super.onResume();resumed=true;}
    @Override protected void onPause(){resumed=false;pause("已暂停，进度已保存，下次可继续");super.onPause();}
    @Override protected void onDestroy(){pause("已暂停");destroyed=true;handler.removeCallbacksAndMessages(null);if(tts!=null)tts.shutdown();io.shutdown();super.onDestroy();}
}
