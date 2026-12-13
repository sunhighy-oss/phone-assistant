package local.phone.assistant;

import org.json.JSONObject;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

/** Only the user's own loopback backend is reachable. Never follow redirects. */
final class ApiClient {
    private String base;
    private String token = "";
    ApiClient(int port) { setPort(port); }
    synchronized void setPort(int port) {
        if (port < 1024 || port > 65535) throw new IllegalArgumentException("端口须为1024到65535");
        base = "http://127.0.0.1:" + port + "/"; token = "";
    }
    synchronized String base() { return base; }
    synchronized JSONObject request(String path, JSONObject data) throws Exception {
        if (!path.startsWith("api/") || path.contains("..")) throw new IllegalArgumentException("接口路径无效");
        if (data != null && token.isEmpty()) token = exchange("api/bootstrap", null).getString("token");
        try { return exchange(path, data); }
        catch (ExpiredToken expired) {
            token = exchange("api/bootstrap", null).getString("token");
            return exchange(path, data); // 401 is rejected before execution, so retry is safe.
        }
    }
    private JSONObject exchange(String path, JSONObject data) throws Exception {
        HttpURLConnection conn = (HttpURLConnection)new URL(base + path).openConnection();
        conn.setInstanceFollowRedirects(false); conn.setConnectTimeout(4000); conn.setReadTimeout(20000);
        try {
            if (data != null) {
                byte[] body = data.toString().getBytes("UTF-8");
                conn.setRequestMethod("POST"); conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type", "application/json");
                conn.setRequestProperty("X-Assistant-Token", token);
                conn.setFixedLengthStreamingMode(body.length);
                try (OutputStream out = conn.getOutputStream()) { out.write(body); }
            }
            int code = conn.getResponseCode();
            if (code == 401) throw new ExpiredToken();
            InputStream input = code >= 400 ? conn.getErrorStream() : conn.getInputStream();
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            if (input != null) try (InputStream in = input) {
                byte[] buffer = new byte[8192]; int count;
                while ((count = in.read(buffer)) != -1) {
                    if (bytes.size() + count > 4 * 1024 * 1024) throw new Exception("后台响应过大");
                    bytes.write(buffer, 0, count);
                }
            }
            JSONObject result;
            try { result = new JSONObject(bytes.toString("UTF-8")); }
            catch (Exception error) { throw new Exception("后台响应无效（HTTP " + code + "）"); }
            if (code < 200 || code >= 300) throw new Exception(result.optString("error", "HTTP " + code));
            return result;
        } finally { conn.disconnect(); }
    }
    byte[] image(String path) throws Exception {
        if (!path.matches("/api/files/[0-9a-f]{32}/capture\\.jpg")) throw new Exception("照片路径无效");
        HttpURLConnection conn = (HttpURLConnection)new URL(base() + path.substring(1)).openConnection();
        conn.setInstanceFollowRedirects(false); conn.setConnectTimeout(4000); conn.setReadTimeout(15000);
        try {
            if (conn.getResponseCode() != 200) throw new Exception("照片读取失败");
            ByteArrayOutputStream bytes = new ByteArrayOutputStream();
            try (InputStream in = conn.getInputStream()) {
                byte[] buffer = new byte[8192]; int count;
                while ((count = in.read(buffer)) != -1) {
                    if (bytes.size() + count > 6 * 1024 * 1024) throw new Exception("照片过大");
                    bytes.write(buffer,0,count);
                }
            }
            return bytes.toByteArray();
        } finally { conn.disconnect(); }
    }
    synchronized JSONObject uploadDocument(java.io.File file,String name) throws Exception {
        token=exchange("api/bootstrap",null).getString("token");
        HttpURLConnection conn=(HttpURLConnection)new URL(base+"api/reader/import?name="+java.net.URLEncoder.encode(name,"UTF-8")).openConnection();
        conn.setInstanceFollowRedirects(false);conn.setConnectTimeout(4000);conn.setReadTimeout(180000);
        try {
            conn.setRequestMethod("POST");conn.setDoOutput(true);conn.setRequestProperty("Content-Type","application/octet-stream");
            conn.setRequestProperty("X-Assistant-Token",token);conn.setFixedLengthStreamingMode(file.length());
            try (InputStream in=new java.io.FileInputStream(file);OutputStream out=conn.getOutputStream()) {
                byte[] buffer=new byte[65536];int count;while((count=in.read(buffer))!=-1)out.write(buffer,0,count);
            }
            int code=conn.getResponseCode();InputStream stream=code>=400?conn.getErrorStream():conn.getInputStream();
            ByteArrayOutputStream output=new ByteArrayOutputStream();
            if(stream!=null)try(InputStream in=stream){byte[] buffer=new byte[4096];int count;while((count=in.read(buffer))!=-1){if(output.size()+count>1024*1024)throw new Exception("导入响应过大");output.write(buffer,0,count);}}
            JSONObject result=new JSONObject(output.toString("UTF-8"));
            if(code<200||code>=300)throw new Exception(result.optString("error","导入失败"));return result;
        } finally {conn.disconnect();}
    }
    private static class ExpiredToken extends Exception { }
}
