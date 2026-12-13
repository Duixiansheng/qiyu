using System;
using System.IO;
using System.Net;
using System.Text;
using System.Drawing;
using System.Diagnostics;
using System.Collections.Generic;
using System.Windows.Forms;
using System.Web.Script.Serialization;
using System.Threading.Tasks;

sealed class PanelApp : Form {
    static string Root = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "QiYu_V1");
    const string Model = "qwen3.5:4b";
    readonly string file;
    readonly Color ink = Color.FromArgb(26,34,49), dim = Color.FromArgb(73,87,107), accent=Color.FromArgb(43,70,142);
    readonly ComboBox context = new ComboBox();
    readonly NumericUpDown limit = new NumericUpDown(), temperature = new NumericUpDown();
    readonly CheckBox custom = new CheckBox(), thinking = new CheckBox();
    readonly TextBox prompt = new TextBox();
    readonly Label status = new Label();
    readonly Button save, probe;

    PanelApp(string config) {
        file = config;
        Text = "栖语 · 模型配置 V1"; StartPosition=FormStartPosition.CenterScreen;
        ClientSize=new Size(756,644); MinimumSize=new Size(690,675); AutoScaleMode=AutoScaleMode.Dpi;
        Font=new Font("Microsoft YaHei UI",10); BackColor=Color.FromArgb(244,247,251); ForeColor=ink;
        var grid=new TableLayoutPanel { Dock=DockStyle.Fill, ColumnCount=1, RowCount=3, Padding=new Padding(24,14,24,14) };
        grid.RowStyles.Add(new RowStyle(SizeType.Absolute,112));
        grid.RowStyles.Add(new RowStyle(SizeType.Percent,100));
        grid.RowStyles.Add(new RowStyle(SizeType.Absolute,100));
        Controls.Add(grid);
        var title=new Panel {Dock=DockStyle.Fill};
        grid.Controls.Add(title,0,0);
        title.Controls.Add(LabelAt("QIYU     /     本地 AI",10,true,accent,0,0,630));
        title.Controls.Add(LabelAt("模型配置",25,true,ink,0,22,630));
        title.Controls.Add(LabelAt("Qwen3.5 4B  ·  设置回复方式，不需要重新下载模型",10,false,dim,0,72,650));
        var form=new TableLayoutPanel { Dock=DockStyle.Fill, BackColor=Color.White, Padding=new Padding(16,10,16,12), ColumnCount=3, RowCount=7 };
        form.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,120));
        form.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,164));
        form.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        foreach (int h in new[]{42,42,42,42,38,26}) form.RowStyles.Add(new RowStyle(SizeType.Absolute,h));
        form.RowStyles.Add(new RowStyle(SizeType.Percent,100));
        grid.Controls.Add(form,0,1);
        context.DropDownStyle=ComboBoxStyle.DropDownList;
        context.Items.AddRange(new object[]{"2048","4096","8192"});
        limit.Minimum=64; limit.Maximum=2048; limit.Increment=32;
        temperature.Minimum=0;temperature.Maximum=2;temperature.Increment=.1m;temperature.DecimalPlaces=2;
        custom.Text="手动设置"; custom.Dock=DockStyle.Fill;
        custom.CheckedChanged+=(s,e)=> temperature.Enabled=custom.Checked;
        thinking.Text="开启推理"; thinking.Dock=DockStyle.Fill;
        Row(form,0,"上下文长度",context,"越长越吃显存，建议先用 4096。");
        Row(form,1,"生成预算",limit,"单位是 token；开启推理后也会消耗此预算。");
        Row(form,2,"回答随机性",temperature,""); form.Controls.Remove(form.GetControlFromPosition(2,2)); form.Controls.Add(custom,2,2);
        Row(form,3,"推理模式",thinking,"复杂问题可试；普通聊天关闭更快。");
        form.Controls.Add(Cell("角色指令"),0,4); form.SetColumnSpan(form.GetControlFromPosition(0,4),3);
        form.Controls.Add(Cell("留空用默认中文助手。例：先给结论，尽量简短。"),0,5); form.SetColumnSpan(form.GetControlFromPosition(0,5),3);
        prompt.Dock=DockStyle.Fill; prompt.Multiline=true; prompt.MaxLength=1500;
        prompt.ScrollBars=ScrollBars.Vertical;prompt.AcceptsReturn=true;
        prompt.AccessibleName="角色指令";form.Controls.Add(prompt,0,6);form.SetColumnSpan(prompt,3);
        var footer=new TableLayoutPanel { Dock=DockStyle.Fill, ColumnCount=1, RowCount=3, Padding=new Padding(0,8,0,0) };
        footer.RowStyles.Add(new RowStyle(SizeType.Absolute,41));footer.RowStyles.Add(new RowStyle(SizeType.Absolute,23));footer.RowStyles.Add(new RowStyle(SizeType.Percent,100));
        grid.Controls.Add(footer,0,2);
        var actions=new FlowLayoutPanel{ Dock=DockStyle.Fill, WrapContents=false };
        save=Btn("保存设置",true);save.Click+=(s,e)=>SaveSettings();
        probe=Btn("检查模型连接",false);probe.Click+=async(s,e)=>await Probe();
        var reset=Btn("恢复默认",false);
        reset.Click+=(s,e)=>{Defaults();Say("已填入默认值，点「保存设置」才生效。",false);};
        var chat=Btn("打开聊天",false);
        chat.Click+=(s,e)=>{try {Process.Start(new ProcessStartInfo("http://127.0.0.1:8765/"){UseShellExecute=true});}
             catch(Exception ex){Say("无法打开浏览器："+ex.Message,true);}};
        actions.Controls.AddRange(new Control[]{save,reset,probe,chat});
        footer.Controls.Add(actions,0,0);
        status.Dock=DockStyle.Fill;status.AutoEllipsis=true;footer.Controls.Add(status,0,1);
        var note=Cell("首次部署需重启栖语一次；此后保存随下一条消息生效。电脑端与手机端共用设置。");
        note.Font=new Font(Font.FontFamily,9); footer.Controls.Add(note,0,2);
        Defaults();
        try { LoadSaved(); }
        catch(Exception) { Say("原设置无法读取，当前显示默认值。保存会替换原设置。",true); }
    }
    Label LabelAt(string text,int size,bool bold,Color color,int x,int y,int w) {
        return new Label {Text=text, Font=new Font(Font.FontFamily,size,bold?FontStyle.Bold:FontStyle.Regular),
             ForeColor=color, Location=new Point(x,y), Size=new Size(w,size+22), UseMnemonic=false};
    }
    Label Cell(string text) {return new Label {Text=text, Dock=DockStyle.Fill, ForeColor=dim,
        TextAlign=ContentAlignment.MiddleLeft, AutoEllipsis=true, UseMnemonic=false};}
    void Row(TableLayoutPanel t,int r,string text,Control input,string hint) {
        t.Controls.Add(Cell(text),0,r); input.AccessibleName=text; input.Anchor=AnchorStyles.Left|AnchorStyles.Right;
        input.Margin=new Padding(4,2,12,2); t.Controls.Add(input,1,r); t.Controls.Add(Cell(hint),2,r);
    }
    Button Btn(string text,bool primary){
        var b=new Button {Text=text,Width=127,Height=35,Margin=new Padding(0,0,9,0)};
        if(primary){b.BackColor=accent;b.ForeColor=Color.White;b.FlatStyle=FlatStyle.Flat;b.FlatAppearance.BorderColor=accent;}
        return b;
    }
    void Say(string message,bool bad){status.ForeColor=bad?Color.FromArgb(154,42,36):accent;status.Text=message;}
    void Defaults(){context.SelectedIndex=1;limit.Value=600;temperature.Value=.7m;custom.Checked=false;temperature.Enabled=false;thinking.Checked=false;prompt.Clear();}
    void LoadSaved(){
        if(!File.Exists(file)){Say("正在使用默认设置。",false);return;}
        if(new FileInfo(file).Length>16384) throw new InvalidDataException();
        var d=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(File.ReadAllText(file,Encoding.UTF8));
        object v;
        if(d.TryGetValue("num_ctx",out v) && v is int && context.Items.Contains(v.ToString()))context.SelectedItem=v.ToString();
        if(d.TryGetValue("num_predict",out v) && v is int && (int)v>=64 && (int)v<=2048)limit.Value=(int)v;
        if(d.TryGetValue("temperature",out v) && (v is int || v is decimal || v is double)){
            decimal val=Convert.ToDecimal(v);if(val>=0 && val<=2)temperature.Value=val;
        }
        custom.Checked=d.TryGetValue("custom_temperature",out v)&&v is bool&&(bool)v;
        thinking.Checked=d.TryGetValue("think",out v)&&v is bool&&(bool)v;
        if(d.TryGetValue("system",out v)&&v is string&&((string)v).Length<=1500)prompt.Text=(string)v;
        Say("已读取上次保存的设置。",false);
    }
    bool SaveSettings(){
        string temp=null;
        try {
            if(!Directory.Exists(Path.GetDirectoryName(file))) throw new DirectoryNotFoundException("找不到 QiYu_V1。");
            var d=new Dictionary<string,object>{{"num_ctx",int.Parse((string)context.SelectedItem)},{"num_predict",(int)limit.Value},
              {"temperature",temperature.Value},{"custom_temperature",custom.Checked},{"think",thinking.Checked},{"system",prompt.Text.Trim()}};
            temp=file+"."+Guid.NewGuid().ToString("N")+".tmp";
            File.WriteAllText(temp,new JavaScriptSerializer().Serialize(d),new UTF8Encoding(false));
            if(File.Exists(file))File.Replace(temp,file,null);else File.Move(temp,file);
            Say("已保存 "+DateTime.Now.ToString("HH:mm:ss")+"。",false);return true;
        }catch(Exception ex){Say("未保存："+ex.Message,true);return false;}
        finally{try{if(temp!=null&&File.Exists(temp))File.Delete(temp);}catch(IOException){}catch(UnauthorizedAccessException){}}
    }
    async Task Probe(){
        probe.Enabled=false;Say("正在检查本机模型…",false);
        try{
            bool found=await Task.Run(()=> {
                var req=(HttpWebRequest)WebRequest.Create("http://127.0.0.1:11439/api/tags");
                req.Proxy=null;req.Timeout=3000;req.ReadWriteTimeout=3000;
                using(var res=req.GetResponse())using(var reader=new StreamReader(res.GetResponseStream(),Encoding.UTF8)){
                    var d=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(reader.ReadToEnd());
                    foreach(var m in (System.Collections.IEnumerable)d["models"]){
                        var row=(Dictionary<string,object>)m; object v;
                        if((row.TryGetValue("name",out v)&&Model.Equals(v))||(row.TryGetValue("model",out v)&&Model.Equals(v)))return true;
                    }
                    return false;
                }
            });
            Say(found?"连接正常：本地 Qwen3.5 4B 可用。":"已连接，但这个服务没有找到 Qwen3.5 4B。",!found);
        }catch(Exception){Say("未连上模型。请先在 QiYu_V1 打开 Start-PC-Qwen35.cmd。",true);}
        finally{probe.Enabled=true;}
    }
    [STAThread] static void Main(string[] args){
        Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
        if(args.Length==2 && args[0]=="--self-test"){
            string p=Path.Combine(Root,"tests","settings-window-test.json");
            try{
                using(var win=new PanelApp(p)){
                    win.CreateControl();win.context.SelectedIndex=0;win.limit.Value=96;win.custom.Checked=true;win.temperature.Value=.2m;
                    win.prompt.Text="设置窗口回归"; if(!win.SaveSettings() || !win.SaveSettings())throw new Exception(win.status.Text);
                }
                using(var win=new PanelApp(p)){
                    if(win.limit.Value!=96 || win.temperature.Value!=.2m || !win.temperature.Enabled || win.context.SelectedIndex!=0 || win.prompt.Text!="设置窗口回归")throw new Exception("read-back failed");
                    win.Defaults();if(win.limit.Value!=600 || win.custom.Checked || win.prompt.Text!="")throw new Exception("default failed");
                }
                File.WriteAllText(args[1],"WINFORMS_SAVE_RELOAD_DEFAULTS_PASS",Encoding.UTF8);
            }catch(Exception ex){File.WriteAllText(args[1],ex.ToString(),Encoding.UTF8);Environment.ExitCode=1;}
            return;
        }
        Application.Run(new PanelApp(Path.Combine(Root,"model-settings.json")));
    }
}
