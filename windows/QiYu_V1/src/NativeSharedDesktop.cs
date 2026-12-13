using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace QiYuDesktop {
sealed class ComposerBox : TextBox {
    bool composing;
    protected override void WndProc(ref Message m) {
        if(m.Msg==0x010D)composing=true; // WM_IME_STARTCOMPOSITION
        if(m.Msg==0x010E||m.Msg==0x0008)composing=false; // WM_IME_ENDCOMPOSITION/WM_KILLFOCUS
        base.WndProc(ref m);
    }
    internal static bool ShouldSend(Keys keyData,bool imeComposing) {
        return !imeComposing&&(keyData==Keys.Enter||keyData==(Keys.Control|Keys.Enter));
    }
    internal bool IsSendKey(KeyEventArgs e){return ShouldSend(e.KeyData,composing);}
    internal KeyEventArgs TestKey(Keys keyData){
        var e=new KeyEventArgs(keyData);OnKeyDown(e);
        if(!e.SuppressKeyPress&&(keyData==(Keys.Shift|Keys.Enter))){
            var msg=Message.Create(Handle,0x0102,(IntPtr)13,(IntPtr)1);
            WndProc(ref msg);
        }
        return e;
    }
}
sealed class ChatForm : Form {
    static readonly Color Paper=Color.FromArgb(244,245,249), White=Color.White, Ink=Color.FromArgb(29,29,31),
        Sub=Color.FromArgb(91,94,104), Accent=Color.FromArgb(0,99,210), Soft=Color.FromArgb(226,237,255),
        Warn=Color.FromArgb(174,47,37);
    static void Round(Control c,int radius){
        using(var path=new System.Drawing.Drawing2D.GraphicsPath()){
            int d=Math.Min(Math.Min(c.Width,c.Height),radius*2);
            if(d<2)return;
            path.AddArc(0,0,d,d,180,90);path.AddArc(c.Width-d,0,d,d,270,90);
            path.AddArc(c.Width-d,c.Height-d,d,d,0,90);path.AddArc(0,c.Height-d,d,d,90,90);
            path.CloseFigure();var old=c.Region;c.Region=new Region(path);if(old!=null)old.Dispose();
        }
    }
    static void Rounded(Control c,int r){
        c.SizeChanged+=(s,e)=>Round(c,r);Round(c,r);
    }
    readonly string project, folder, proof;
    readonly RichTextBox chat = new RichTextBox();
    Font chatNormal,chatBold;
    readonly ComposerBox input = new ComposerBox();
    readonly ComboBox mode = new ComboBox();
    readonly Label status = new Label(), phone = new Label(), bar = new Label();
    readonly Button send, stop, link, approve, deny, reset, scan;
    readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer();
    readonly List<Dictionary<string,object>> transcript = new List<Dictionary<string,object>>();
    Process bridge;
    string token="", baseUrl="", pending="", peer="";
    bool closing=false, ready=false, busy=false, lan=false, polling=false;
    HttpWebRequest active;
    readonly string[] modes={"talk","rewrite","learn"};

    public ChatForm(string test) {
        proof=test;
        folder=AppDomain.CurrentDomain.BaseDirectory;
        project=Path.Combine(folder,"QiYu_V1");
        bool formal=Array.IndexOf(Environment.GetCommandLineArgs(),"--formal")>=0;
        Text="栖语 V14.4 · "+(formal?"正式空间":File.Exists(Path.Combine(project,"shared-v7","test-space.flag"))?"测试空间":"双人空间");
        StartPosition=FormStartPosition.CenterScreen;
        ClientSize=new Size(1070,725); MinimumSize=new Size(810,640);
        AutoScaleMode=AutoScaleMode.Dpi;
        Font=new Font("Microsoft YaHei UI",10);
        BackColor=Paper; ForeColor=Ink;
        if(proof!=null){ShowInTaskbar=false;Opacity=0;}
        var root=new TableLayoutPanel{Dock=DockStyle.Fill,ColumnCount=2,RowCount=1,Margin=Padding.Empty};
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,252));
        root.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        root.RowStyles.Add(new RowStyle(SizeType.Percent,100));Controls.Add(root);
        var panel=new FlowLayoutPanel{Dock=DockStyle.Fill,FlowDirection=FlowDirection.TopDown,WrapContents=false,AutoScroll=true,
            Padding=new Padding(16,10,8,8),BackColor=Paper,Margin=Padding.Empty};
        root.Controls.Add(panel,0,0);
        var brand=Label("栖语",19,true,Ink);brand.Dock=DockStyle.None;brand.Size=new Size(200,54);
        panel.Controls.Add(brand);
        SideLabel(panel,"个人空间",9,true,32);
        reset=Button("新对话",false,200);reset.Click+=(s,e)=>Reset();panel.Controls.Add(reset);
        var mine=Button("我的称呼和角色",false,200);mine.Click+=async(s,e)=>await MyProfile();panel.Controls.Add(mine);
        var notes=Button("双人记忆",false,200);
        var menu=new ContextMenuStrip();
        menu.Items.Add("我的记忆 · 管理",null,async(s,e)=>await MemoryPanel());
        foreach(string cmd in new[]{"临时聊 ","查看共同记忆","共同记住 ","忘掉共同记忆 ","查记忆 我 最近 "}){
            string draft=cmd;
            menu.Items.Add(cmd,null,(s,e)=>{
                if(input.TextLength>0||busy){Footer("请先处理当前输入。",true);return;}
                input.Text=draft;input.SelectionStart=draft.Length;input.Focus();
            });
        }
        menu.Items.Add("恢复我的最近 10 轮",null,async(s,e)=>await OwnHistory(false));
        menu.Items.Add("清空我的聊天记录",null,async(s,e)=>await OwnHistory(true));
        notes.Click+=(s,e)=>menu.Show(notes,0,notes.Height);panel.Controls.Add(notes);
        var cfg=Button("模型设置",false,200);cfg.Click+=(s,e)=>OpenSettings();panel.Controls.Add(cfg);
        SideLabel(panel,"手机与平板",9,true,44);
        phone.Width=200;phone.Height=78;phone.Padding=new Padding(10,7,8,5);phone.BackColor=White;phone.ForeColor=Sub;Rounded(phone,11);
        phone.Text="点「显示配对二维码」\r\n再用平板扫码。";phone.AutoEllipsis=true;
        panel.Controls.Add(phone);
        link=Button("开启平板连接",false,200);link.Click+=async(s,e)=>await Command(lan?"lan-stop":"lan-start",null);panel.Controls.Add(link);
        scan=Button("显示配对二维码",true,200);scan.Enabled=false;scan.Click+=async(s,e)=>{
            if(!lan)await Command("lan-start",null);
            if(!lan)return;
            Dictionary<string,object> peers;try{peers=await Task.Run(()=>Query("/desktop/status",null));}catch(Exception ex){Footer(ex.Message,true);return;}
            if(Bool(peers,"has_identity"))await ManageDevices();else await ShowPairQr();
        };panel.Controls.Add(scan);panel.Controls.SetChildIndex(scan,panel.Controls.IndexOf(link));
        approve=Button("允许这台设备",true,200);approve.Visible=false;approve.Click+=async(s,e)=>{
            string id=pending,who=peer;
            if(id.Length>0 && MessageBox.Show(this,"允许你正在操作的设备「"+who+"」连接这台电脑？","确认平板配对",
                MessageBoxButtons.YesNo,MessageBoxIcon.Question)==DialogResult.Yes)await Command("approve",id);
        };panel.Controls.Add(approve);
        deny=Button("拒绝申请",false,200);deny.Visible=false;deny.Click+=async(s,e)=>await Command("deny",pending);panel.Controls.Add(deny);

        var retry=Button("检查模型连接",false,200);retry.Click+=async(s,e)=>await Command("engine",null);panel.Controls.Add(retry);

        var main=new TableLayoutPanel{Dock=DockStyle.Fill,ColumnCount=1,RowCount=4,Padding=new Padding(28,18,28,22),BackColor=White,Margin=new Padding(0)};
        main.RowStyles.Add(new RowStyle(SizeType.Absolute,54));main.RowStyles.Add(new RowStyle(SizeType.Percent,100));
        main.RowStyles.Add(new RowStyle(SizeType.Absolute,26));main.RowStyles.Add(new RowStyle(SizeType.Absolute,96));root.Controls.Add(main,1,0);
        var row=new TableLayoutPanel{Dock=DockStyle.Fill,ColumnCount=3,RowCount=1};
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,104));
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,146));
        row.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        row.Controls.Add(Label("当前对话",14,true,Ink),0,0);
        status.Dock=DockStyle.Fill;status.TextAlign=ContentAlignment.MiddleRight;status.Text="正在启动…";status.ForeColor=Sub;
        row.Controls.Add(status,2,0);
        mode.Anchor=AnchorStyles.Left;mode.AccessibleName="聊天方式";
        mode.DropDownStyle=ComboBoxStyle.DropDownList;mode.Width=145;
        mode.Items.AddRange(new object[]{"直接聊","改一段话","讲懂概念"});mode.SelectedIndex=0;
        row.Controls.Add(mode,1,0);main.Controls.Add(row,0,0);
        chat.Dock=DockStyle.Fill;chat.ReadOnly=true;chat.BorderStyle=BorderStyle.None;chat.BackColor=White;chat.ForeColor=Ink;
        chat.Font=new Font(Font.FontFamily,11);chatNormal=chat.Font;chatBold=new Font(chatNormal,FontStyle.Bold);chat.DetectUrls=false;chat.AccessibleName="当前对话";
        chat.Padding=new Padding(5);var stage=new Panel{Dock=DockStyle.Fill};
        stage.Controls.Add(chat);main.Controls.Add(stage,0,1);
        var intro=new TableLayoutPanel{Dock=DockStyle.Fill,RowCount=4,ColumnCount=1};
        intro.RowStyles.Add(new RowStyle(SizeType.Percent,45));
        intro.RowStyles.Add(new RowStyle(SizeType.Absolute,56));
        intro.RowStyles.Add(new RowStyle(SizeType.Absolute,76));
        intro.RowStyles.Add(new RowStyle(SizeType.Percent,55));
        var greeting=Label("今天想聊什么？",21,true,Ink);greeting.TextAlign=ContentAlignment.MiddleCenter;
        var hint=Label("普通聊天会共享记忆，对方可能从回答中了解你的发言。\r\n想单独聊一条？在「双人记忆」里选择「临时聊」。",10,false,Sub);
        hint.TextAlign=ContentAlignment.TopCenter;
        intro.Controls.Add(greeting,0,1);intro.Controls.Add(hint,0,2);
        stage.Controls.Add(intro);intro.BringToFront();
        chat.Visible=false;
        chat.TextChanged+=(s,e)=>{bool empty=chat.TextLength==0;intro.Visible=empty;chat.Visible=!empty;};
        bar.Font=new Font(Font.FontFamily,9);
        bar.Dock=DockStyle.Fill;bar.AutoEllipsis=true;bar.TextAlign=ContentAlignment.MiddleLeft;bar.ForeColor=Sub;
        bar.Text="Enter 发送 · Shift + Enter 换行 · 普通聊天自动共享记忆";main.Controls.Add(bar,0,2);
        var compose=new TableLayoutPanel{Dock=DockStyle.Fill,ColumnCount=2,RowCount=1,BackColor=Paper,Padding=new Padding(12,10,6,8)};
        Rounded(compose,18);input.BorderStyle=BorderStyle.None;input.BackColor=Paper;input.ForeColor=Ink;
        compose.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));compose.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,102));
        input.Dock=DockStyle.Fill;input.Multiline=true;input.AcceptsReturn=true;input.ScrollBars=ScrollBars.None;
        input.Font=new Font(Font.FontFamily,11);input.AccessibleName="输入消息";input.MaxLength=2500;
        compose.Controls.Add(input,0,0);
        var buttons=new FlowLayoutPanel{Dock=DockStyle.Fill,FlowDirection=FlowDirection.TopDown,Padding=new Padding(0,11,0,0)};
        send=Button("发送",true,91);send.Click+=async(s,e)=>{input.Focus();await SendFromBox();};
        stop=Button("停止",false,91);stop.Visible=false;stop.Click+=(s,e)=>{var a=active;if(a!=null)a.Abort();};
        buttons.Controls.Add(send);buttons.Controls.Add(stop);compose.Controls.Add(buttons,1,0);main.Controls.Add(compose,0,3);
        input.KeyDown+=async(s,e)=>{if(input.IsSendKey(e)){e.SuppressKeyPress=true;await SendFromBox();}};
        input.TextChanged+=(s,e)=>UpdateButtons();
        timer.Interval=1750;timer.Tick+=async(s,e)=>await Poll();
        Shown+=async(s,e)=>await StartUp();
        FormClosing+=(s,e)=>CloseBridge();
        Reset();UpdateButtons();
    }

    Label Label(string s,int size,bool bold,Color color){
        return new Label{Text=s, Dock=DockStyle.Fill, TextAlign=ContentAlignment.MiddleLeft,
            Font=new Font(Font.FontFamily,size,bold?FontStyle.Bold:FontStyle.Regular),ForeColor=color,AutoEllipsis=true};
    }
    void SideLabel(FlowLayoutPanel p,string text,int size,bool bold,int height){
        var x=Label(text,size,bold,Sub);x.Dock=DockStyle.None;x.Width=200;x.Height=height;
        p.Controls.Add(x);
    }
    Button Button(string s,bool primary,int w){
        bool nav=w==200;
        var b=new Button{Text=s,Width=w,Height=38,FlatStyle=FlatStyle.Flat,Margin=new Padding(2,2,0,2),
            BackColor=primary?Accent:nav?Paper:White,ForeColor=primary?White:Ink,UseVisualStyleBackColor=false};
        b.FlatAppearance.BorderSize=0;
        b.FlatAppearance.MouseOverBackColor=primary?Color.FromArgb(0,81,180):Color.FromArgb(231,233,240);
        b.FlatAppearance.MouseDownBackColor=primary?Color.FromArgb(0,68,150):Soft;
        if(nav&&!primary){
            b.TextAlign=ContentAlignment.MiddleLeft;b.Padding=new Padding(38,0,0,0);
            string glyph=s=="新对话"?"\uE710":s=="我的称呼和角色"?"\uE77B":s=="双人记忆"?"\uE8F1":
                s=="模型设置"?"\uE713":s=="开启平板连接"?"\uE70A":s=="拒绝申请"?"\uE711":"\uE895";
            var icons=new Font("Segoe MDL2 Assets",12);
            b.Disposed+=(sender,e)=>icons.Dispose();
            b.Paint+=(sender,e)=>TextRenderer.DrawText(e.Graphics,glyph,icons,new Rectangle(6,0,30,b.Height),
                b.Enabled?Accent:Sub,TextFormatFlags.HorizontalCenter|TextFormatFlags.VerticalCenter);
        }
        if(primary)b.EnabledChanged+=(sender,e)=>b.BackColor=b.Enabled?Accent:Color.FromArgb(217,222,231);
        Rounded(b,nav?10:12);return b;
    }
    void Footer(string text,bool warning){bar.ForeColor=warning?Warn:Sub;bar.Text=text;}
    void UpdateButtons(){send.Enabled=ready&&!busy&&input.Text.Trim().Length>0;send.Visible=!busy;stop.Visible=busy;link.Enabled=baseUrl.Length>0;}
    void Line(string message,Color color,bool bold) {
        chat.SelectionStart=chat.TextLength;chat.SelectionLength=0;chat.SelectionColor=color;
        chat.SelectionFont=bold?chatBold:chatNormal;
        chat.SelectedText=message;chat.SelectionStart=chat.TextLength;chat.ScrollToCaret();
    }
    string retryText="", retryTurn="";
    void Reset(){
        if(busy){Footer("请先停止这条回复，再开启新对话。",true);return;}
        retryText="";transcript.Clear();chat.Clear();input.Clear();
        input.Focus();
    }
    string ReadLabel(){
        using(var f=new Form{Text="为这台手机命名",Width=355,Height=168,StartPosition=FormStartPosition.CenterParent,MinimizeBox=false,MaximizeBox=false,FormBorderStyle=FormBorderStyle.FixedDialog})
        using(var edit=new TextBox{Left=16,Top=35,Width=305,MaxLength=24})
        using(var prompt=new Label{Text="用能认出是谁的名字，例如「手机 A」。",Left=16,Top=12,Width=300})
        using(var go=new Button{Text="生成二维码",Left=210,Top=74,Width=110,DialogResult=DialogResult.OK}){
            f.Controls.AddRange(new Control[]{prompt,edit,go});f.AcceptButton=go;
            return f.ShowDialog(this)==DialogResult.OK?edit.Text.Trim():null;
        }
    }
    async Task ShowPairQr(){
        var name=ReadLabel();if(!String.IsNullOrWhiteSpace(name))await ShowInvite(name,null);
    }
    async Task ShowInvite(string name,string deviceId){
        try{
            var data=new Dictionary<string,object>{{"label",name}};if(deviceId!=null)data["device_id"]=deviceId;
            var d=await Task.Run(()=>Query("/desktop/qr",data));
            var bytes=Convert.FromBase64String(Str(d,"png"));
            using(var stream=new MemoryStream(bytes))
            using(var image=Image.FromStream(stream))
            using(var f=new Form{Text="栖语共享空间 · "+name,StartPosition=FormStartPosition.CenterParent,ClientSize=new Size(348,414),BackColor=White,MaximizeBox=false,MinimizeBox=false}){
                var pic=new PictureBox{Dock=DockStyle.Fill,Image=image,SizeMode=PictureBoxSizeMode.Zoom,AccessibleName="栖语共享空间邀请二维码"};
                var label=Label("仅给要绑定的手机扫。二维码五分钟内有效、只能用一次。",10,false,Sub);
                label.Dock=DockStyle.Bottom;label.Height=53;label.TextAlign=ContentAlignment.MiddleCenter;
                f.Controls.Add(pic);f.Controls.Add(label);f.ShowDialog(this);
            }
        }catch(Exception e){if(!closing)Footer(e.Message,true);}
    }
    async Task ManageDevices(){
        try{
            var d=await Task.Run(()=>Query("/desktop/status",null));
            object any;if(!d.TryGetValue("devices",out any)){return;}
            var rows=any as System.Collections.IEnumerable;
            if(rows==null)return;
            var devices=new List<Dictionary<string,object>>();
            foreach(var item in rows){var row=item as Dictionary<string,object>;if(row!=null)devices.Add(row);}
            if(devices.Count==0){Footer("没有已配对的手机。",false);return;}
            using(var f=new Form{Text="共享空间的设备",ClientSize=new Size(365,243),StartPosition=FormStartPosition.CenterParent,MinimizeBox=false,MaximizeBox=false})
            using(var list=new ListBox{Left=12,Top=12,Width=338,Height=154})
            using(var revoke=new Button{Text="撤销访问",Left=12,Top=182,Width=90})
            using(var rebind=new Button{Text="生成换绑二维码",Left=115,Top=182,Width=160}){
                int choice=0;
                foreach(var row in devices)list.Items.Add(Str(row,"label")+"  ·  "+(Convert.ToInt32(row["active"])==1?"已连接":"已移除"));
                list.SelectedIndex=0;
                revoke.Click+=(sender,e)=>{choice=1;f.DialogResult=DialogResult.OK;};rebind.Click+=(sender,e)=>{choice=2;f.DialogResult=DialogResult.OK;};
                f.Controls.AddRange(new Control[]{list,revoke,rebind});
                if(f.ShowDialog(this)!=DialogResult.OK||list.SelectedIndex<0)return;
                var chosenRow=devices[list.SelectedIndex];string id=Str(chosenRow,"id"),name=Str(chosenRow,"label");
                if(choice==2){await ShowInvite(name,id);return;}
                if(choice==1&&MessageBox.Show(this,"撤销「"+name+"」的访问？本地数据会保留。","撤销访问",MessageBoxButtons.YesNo)==DialogResult.Yes)
                    Apply(await Task.Run(()=>Query("/desktop/revoke",new Dictionary<string,object>{{"device_id",id}})));
            }
        }catch(Exception e){if(!closing)Footer(e.Message,true);}
    }

    async Task OwnHistory(bool clear){
        if(busy||input.TextLength>0){Footer("请先处理当前消息。",true);return;}
        if(clear&&MessageBox.Show(this,"永久清空本人的聊天记录？本人的发言将退出自动记忆，置顶内容和对方已有的记录会保留。","清空记录",MessageBoxButtons.YesNo)!=DialogResult.Yes)return;
        busy=true;UpdateButtons();
        try{
            var data=await Task.Run(()=>Query("/api/history",clear?new Dictionary<string,object>{{"confirm","clear-own"}}:null));
            transcript.Clear();chat.Clear();retryText="";
            if(!clear)foreach(object item in (System.Collections.IEnumerable)data["messages"]){
                var m=(Dictionary<string,object>)item;
                transcript.Add(m);
                Line(Str(m,"role")=="user"?"\n你\n":"\n栖语\n",Accent,true);Line(Str(m,"content")+"\n",Ink,false);
            }
            Footer(clear?"已清空本人的聊天记录。":"已恢复最近 "+transcript.Count/2+" 轮。",false);
        }catch(Exception ex){Footer(ex.Message,true);}
        finally{busy=false;UpdateButtons();}
    }
    async Task MemoryPanel(){
        int page=0;
        var request=new Dictionary<string,object>();
        while(!closing){
            request["page"]=page;
            Dictionary<string,object> data;
            try{data=await Task.Run(()=>Query("/api/memory",request));}
            catch(Exception ex){Footer(ex.Message,true);return;}
            if(closing)return;
            using(var f=new Form{Text="我的记忆 · "+Str(data,"space")+" · "+Str(data,"mode")+" · 第"+(page+1)+"页",ClientSize=new Size(680,470),StartPosition=FormStartPosition.CenterParent,Font=this.Font}){
                var list=new ListBox{Left=16,Top=15,Width=648,Height=190,HorizontalScrollbar=true};
                var rows=new List<Dictionary<string,object>>();
                foreach(var v in (System.Collections.IEnumerable)data["items"]){
                    var row=(Dictionary<string,object>)v;rows.Add(row);
                    list.Items.Add(Str(row,"heading")+"   "+Str(row,"text").Replace("\n"," "));
                }
                var src=new TextBox{Left=16,Top=210,Width=648,Height=70,ReadOnly=true,Multiline=true,ScrollBars=ScrollBars.Vertical};
                var edit=new TextBox{Left=16,Top=292,Width=648,Height=85,Multiline=true,ScrollBars=ScrollBars.Vertical,MaxLength=2500};
                var save=new Button{Text="保存纠正",Left=446,Top=415,Width=105,Height=36};
                var toggle=new Button{Left=558,Top=415,Width=105,Height=36};
                var prev=new Button{Text="上一页",Left=16,Top=415,Width=95,Height=36,Enabled=page>0};
                var next=new Button{Text="下一页",Left=120,Top=415,Width=95,Height=36,Enabled=Bool(data,"more")};
                var tip=new Label{Text="纠正和停用只影响以后自动引用。旧对话仍保留，建议新建对话。",Left=16,Top=385,Width=648};
                f.Controls.AddRange(new Control[]{list,src,edit,save,toggle,prev,next,tip});
                string action=null;
                prev.Click+=(s,e)=>{page--;action="list";f.Close();};
                next.Click+=(s,e)=>{page++;action="list";f.Close();};
                list.SelectedIndexChanged+=(s,e)=>{
                    if(list.SelectedIndex<0)return;
                    var r=rows[list.SelectedIndex];bool hidden=Str(r,"status")=="hidden";
                    src.Text="原文 #"+Str(r,"src")+"  "+Str(r,"body");edit.Text=Str(r,"text");
                    edit.ReadOnly=hidden;save.Enabled=!hidden;toggle.Text=hidden?"恢复":"停用";
                };
                if(rows.Count>0)list.SelectedIndex=0;
                else{src.Text="暂无可管理的记忆";save.Enabled=toggle.Enabled=false;}
                save.Click+=(s,e)=>{action="edit";f.Close();};
                toggle.Click+=(s,e)=>{action=toggle.Text=="恢复"?"restore":"hide";f.Close();};
                f.ShowDialog(this);
                if(action==null)return;
                request=new Dictionary<string,object>{{"op",action}};
                if(action!="list"){
                    var r=rows[list.SelectedIndex];
                    foreach(string key in new[]{"src","revision","turn"})request[key]=r[key];
                    request["text"]=edit.Text;
                }
            }
        }
    }
    async Task MyProfile(){
        try{
            var data=await Task.Run(()=>Query("/api/profile",null));
            using(var f=new Form{Text="我的设定 · 仅电脑端",ClientSize=new Size(420,338),StartPosition=FormStartPosition.CenterParent,Font=Font}){
                var nick=new TextBox{Top=38,Left=18,Width=380,MaxLength=24,Text=Str(data,"nickname")};
                var role=new TextBox{Top=104,Left=18,Width=380,Height=130,Multiline=true,ScrollBars=ScrollBars.Vertical,MaxLength=1400,Text=Str(data,"persona")};
                var temp=new TextBox{Top=249,Left=237,Width=100,Text=Str(data,"temperature")};
                f.Controls.AddRange(new Control[]{new Label{Text="希望栖语怎么称呼你？",Top=10,Left=18,Width=360},nick,
                    new Label{Text="角色、语气和回答偏好",Top=75,Left=18,Width=360},role,
                    new Label{Text="温度 0–1.5（可留空）",Left=18,Top=250,Width=215},temp,
                    new Button{Text="保存",DialogResult=DialogResult.OK,Left=298,Top=289,Width=100,Height=34}});
                if(f.ShowDialog(this)!=DialogResult.OK)return;
                double value;
                data["temperature"]=null;
                if(temp.Text.Trim().Length>0){
                    if(!double.TryParse(temp.Text,out value)||!(value>=0&&value<=1.5))throw new Exception("温度请填 0 到 1.5。");
                    data["temperature"]=value;
                }
                data["nickname"]=nick.Text;data["persona"]=role.Text;
                await Task.Run(()=>Query("/api/profile",data));Footer("电脑端设定已保存。",false);
            }
        }catch(Exception ex){Footer(ex.Message,true);}
    }
    void OpenSettings(){
        try{
            string f=Path.Combine(folder,"栖语模型配置.exe");
            if(!File.Exists(f))throw new FileNotFoundException();
            Process.Start(new ProcessStartInfo(f){WorkingDirectory=folder,UseShellExecute=true});
        }catch(Exception){Footer("找不到模型配置工具。请确认它还在项目目录。",true);}
    }
    static string Str(Dictionary<string,object> x,string k){object v;return x.TryGetValue(k,out v)&&v!=null?Convert.ToString(v):"";}
    static bool Bool(Dictionary<string,object> x,string k){object v;return x.TryGetValue(k,out v)&&v is bool&&(bool)v;}
    static JavaScriptSerializer Json(){return new JavaScriptSerializer();}
    static Dictionary<string,object> Obj(string s){return Json().Deserialize<Dictionary<string,object>>(s);}
    HttpWebRequest Req(string path, bool post) {
        var u=new Uri(baseUrl+path);var r=(HttpWebRequest)WebRequest.Create(u);
        r.Proxy=null;r.AllowAutoRedirect=false;r.Timeout=205000;r.ReadWriteTimeout=205000;
        r.Headers.Set("X-Qiyu-Desktop",token);
        r.CookieContainer=new CookieContainer();r.CookieContainer.Add(u,new Cookie("qiyu",token,"/"));
        if(post){r.Method="POST";r.ContentType="application/json; charset=utf-8";}
        return r;
    }
    void Write(HttpWebRequest r,object payload) {
        byte[] b=Encoding.UTF8.GetBytes(Json().Serialize(payload));r.ContentLength=b.Length;
        using(var f=r.GetRequestStream())f.Write(b,0,b.Length);
    }
    Dictionary<string,object> Query(string route,Dictionary<string,object> data){
        var q=Req(route,data!=null);
        try{
            if(data!=null)Write(q,data);
            using(var r=q.GetResponse())using(var f=new StreamReader(r.GetResponseStream(),Encoding.UTF8))return Obj(f.ReadToEnd());
        }catch(WebException ex){
            if(ex.Response!=null)try{using(var res=ex.Response)using(var rd=new StreamReader(res.GetResponseStream(),Encoding.UTF8)){
                var body=Obj(rd.ReadToEnd());var why=Str(body,"error");if(why.Length>0)throw new InvalidOperationException(why);
            }}catch(InvalidOperationException){throw;}catch(Exception){}
            throw;
        }
    }
    void Boot(){
        var py=Environment.GetEnvironmentVariable("QIYU_PYTHON");
        if(String.IsNullOrWhiteSpace(py))py=Path.Combine(project,"runtime","python.exe");
        var script=Path.Combine(project,"src","shared_desktop.py");
        if(!File.Exists(py)||!File.Exists(script))throw new FileNotFoundException("项目目录里的 QiYu_V1 目录不完整。");
        var p=new ProcessStartInfo(py,"-X utf8 -u \""+script+"\""){
            WorkingDirectory=project,UseShellExecute=false,CreateNoWindow=true,RedirectStandardInput=true,
            RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8};
        if(Array.IndexOf(Environment.GetCommandLineArgs(),"--formal")>=0)p.EnvironmentVariables["QIYU_FORMAL"]="1";
        if(proof!=null)p.EnvironmentVariables["QIYU_SHARED_TEST"]="1";bridge=new Process{StartInfo=p};
        bridge.ErrorDataReceived+=(s,e)=>{};bridge.OutputDataReceived+=(s,e)=>{};
        bridge.Start();bridge.BeginErrorReadLine();
        var first=bridge.StandardOutput.ReadLine();
        if(first==null)throw new InvalidOperationException("桌面连接服务没有启动。");
        var o=Obj(first);int port=Convert.ToInt32(o["port"]);string id=Str(o,"token");
        if(port<1||port>65535||!System.Text.RegularExpressions.Regex.IsMatch(id,"^[A-Za-z0-9_-]{32,100}$"))
            throw new InvalidOperationException("桌面服务响应异常。");
        baseUrl="http://127.0.0.1:"+port;token=id;
        // Drain the now quiet stdout in a background worker; never print local auth data.
        var child=bridge;Task.Run(()=>{try{child.StandardOutput.ReadToEnd();}catch(Exception){}});
    }
    async Task StartUp(){
        try{
            await Task.Run((Action)Boot);
            if(closing)return;
            var q=await Task.Run(()=>Query("/desktop/engine",new Dictionary<string,object>()));
            if(closing)return;
            Apply(q);timer.Start();
            if(proof==null&&Bool(q,"has_identity"))await Command("lan-start",null);
            if(proof!=null){
                TestRender();
                if(ComposerBox.ShouldSend(Keys.Enter,true)||ComposerBox.ShouldSend(Keys.Control|Keys.Enter,true)||ComposerBox.ShouldSend(Keys.Shift|Keys.Enter,false))
                    throw new InvalidOperationException("IME or newline would incorrectly submit.");
                input.Text="请用一句";input.SelectionStart=input.TextLength;
                var line=input.TestKey(Keys.Shift|Keys.Enter);
                if(line.SuppressKeyPress||input.Text!="请用一句\r\n"||busy)throw new InvalidOperationException("Shift+Enter did not insert a newline.");
                input.AppendText("很短的中文打招呼。");
                var key=input.TestKey(Keys.Enter);
                if(!key.SuppressKeyPress||!busy)throw new InvalidOperationException("Enter did not submit.");
                var until=DateTime.UtcNow.AddSeconds(85);
                while(busy&&DateTime.UtcNow<until)await Task.Delay(25);
                bool ok=!busy&&input.TextLength==0;
                if(!ok||!ready||transcript.Count!=2||!chat.Text.EndsWith(Str(transcript[1],"content").Replace("\r\n","\n")+"\n")||chat.Text.Contains("正在回复…"))throw new InvalidOperationException("Desktop streaming test did not produce a complete reply.");
                File.WriteAllText(proof,"WINDOWS_NATIVE_ENTER_SEND_SHIFT_NEWLINE_AND_REAL_REPLY_PASS",Encoding.UTF8);
                Close();
            }
        }catch(Exception e){
            if(closing)return;
            status.Text="需要检查模型";status.ForeColor=Warn;Footer(e.Message,true);
            if(proof!=null){File.WriteAllText(proof,e.ToString(),Encoding.UTF8);Environment.ExitCode=1;Close();}
        }
    }
    void Apply(Dictionary<string,object> d){
        ready=Bool(d,"model_ready");lan=Bool(d,"lan_on");
        status.Text=ready?"●  模型已就绪":"模型未连接";status.ForeColor=ready?Color.FromArgb(26,118,70):Warn;
        pending=Str(d,"ticket");peer=Str(d,"pending");
        string name=Str(d,"device"), address=Str(d,"address");
        if(!lan)phone.Text="点「显示配对二维码」\r\n再用平板扫码。";
        else if(peer.Length>0)phone.Text=(Bool(d,"approved")?"等待设备完成：":"待确认：")+peer+"\r\n"+address;
        else if(name.Length>0)phone.Text=name+"\r\n"+address;
        else phone.Text=(Bool(d,"has_identity")?"请重新扫码 / 换绑":"请显示配对二维码")+"\r\n"+address;
        approve.Visible=lan&&pending.Length>0&&!Bool(d,"approved");
        deny.Visible=approve.Visible;scan.Visible=true;scan.Enabled=true;scan.Text=Bool(d,"has_identity")?"重新扫码 / 换绑":"显示配对二维码";
        link.Text=lan?"关闭平板连接":"开启平板连接";
        UpdateButtons();
    }
    async Task Poll(){
        if(closing||polling||baseUrl.Length==0||busy)return;polling=true;
        try{var d=await Task.Run(()=>Query("/desktop/status",null));if(!closing)Apply(d);}
        catch(Exception){if(!closing){ready=false;status.Text="本地服务断开";UpdateButtons();}}
        finally{polling=false;}
    }
    async Task Command(string op,string id){
        if(baseUrl.Length==0||closing)return;
        if(op=="lan-stop"&&MessageBox.Show(this,"这会断开正在连接的平板，不影响电脑聊天。","关闭平板连接",MessageBoxButtons.YesNo)==DialogResult.No)return;
        Footer("正在处理…",false);link.Enabled=false;
        try{
            var data=new Dictionary<string,object>();if(id!=null)data["ticket"]=id;
            var d=await Task.Run(()=>Query("/desktop/"+op,data));
            if(!closing){Apply(d);Footer("Enter 发送 · Shift + Enter 换行 · 普通聊天自动共享记忆",false);if(!timer.Enabled)timer.Start();}
        }catch(Exception e){if(!closing){Footer(e.Message,true);}}
        finally{if(!closing)UpdateButtons();}
    }
    static Dictionary<string,object> Msg(string role,string s){return new Dictionary<string,object>{{"role",role},{"content",s}};}
    async Task<bool> SendFromBox(){
        string text=input.Text.Trim();
        if(!ready||busy||text.Length==0||closing)return false;
        int size=text.Length;
        foreach(var m in transcript)size+=Str(m,"content").Length;
        var next=new List<Dictionary<string,object>>(transcript);
        while(next.Count>=2 && (size>32000||next.Count>=20)){
            size-=Str(next[0],"content").Length+Str(next[1],"content").Length;
            next.RemoveRange(0,2);
        }
        next.Add(Msg("user",text));
        if(retryText!=text){retryText=text;retryTurn=Guid.NewGuid().ToString("N");}
        var summary=new StringBuilder();
        int dropped=transcript.Count-next.Count+1;
        for(int i=0;i<dropped;i+=2){
            string line=Str(transcript[i],"content");
            if(line.StartsWith("临时聊 ")||line.StartsWith("查看")||line.StartsWith("查记忆")||line.StartsWith("忘掉")||line.StartsWith("共同记住"))continue;
            int n=Math.Min(70,line.Length);
            if(n>0&&char.IsHighSurrogate(line[n-1]))n--;
            if(summary.Length+ n>850)summary.Remove(0,summary.ToString().IndexOf('\n')+1);
            summary.Append(line.Substring(0,n)).Append('\n');
        }
        var payload=new Dictionary<string,object>{{"summary",summary.ToString()},{"mode",modes[mode.SelectedIndex]},{"messages",next},{"turn_id",retryTurn}};
        string preserved=chat.Rtf;
        busy=true;input.Clear();AddTurn(text);Footer("正在回复…",false);UpdateButtons();
        try{
            var request=Req("/api/chat",true);active=request;
            var result=await Task.Run(()=>{
                Write(request,payload);var b=new StringBuilder();bool done=false;var pace=Stopwatch.StartNew();int queued=0;int painted=0;
                using(var res=request.GetResponse())using(var stream=new StreamReader(res.GetResponseStream(),Encoding.UTF8)){
                    string line;while((line=stream.ReadLine())!=null){
                        if(line.Length==0)continue;
                        var d=Obj(line);string why=Str(d,"error");
                        if(why.Length>0)throw new InvalidOperationException(why);
                        b.Append(Str(d,"text"));
                        if(b.Length>24000)throw new InvalidOperationException("回复太长。");
                        if(pace.ElapsedMilliseconds>65 && b.Length>0 && !closing){
                            int end=b.Length,start=queued;
                            if(end>start && (char.IsHighSurrogate(b[end-1])||b[end-1]=='\r'))end--;
                            if(end>start){
                                string part=b.ToString(start,end-start);int through=end;
                                BeginInvoke((Action)(()=>{if(active==request&&!closing&&painted==start){Line(part,Ink,false);painted=through;}}));
                                queued=end;
                            }
                            pace.Restart();
                        }
                        if(Bool(d,"done")){done=true;break;}
                    }
                }
                if(!done||b.Length==0)throw new InvalidOperationException("没收到完整回复，请重试。");
                return new Tuple<string,Func<int>>(b.ToString(),()=>painted);
            });
            if(closing)return false;
            string answer=result.Item1;
            int shown=result.Item2();active=null;
            Line(answer.Substring(shown)+"\n",Ink,false);transcript.Add(Msg("user",text));
            retryText="";
            transcript.Add(Msg("assistant",answer));
            Footer("Enter 发送 · Shift + Enter 换行 · 普通聊天自动共享记忆",false);return true;
        }catch(Exception e){
            if(closing)return false;
            active=null;RestoreChat(preserved);
            if(input.Text.Length==0)input.Text=text;
            var x=e as WebException;
            Footer(x!=null&&x.Status==WebExceptionStatus.RequestCanceled?"已停止。原输入已保留。":e.Message+" 原输入已保留。",true);
            return false;
        }finally{active=null;busy=false;if(!closing)UpdateButtons();}
    }
    void AddTurn(string text){
        Line("\n你\n",Accent,true);Line(text+"\n",Ink,false);Line("\n栖语\n",Accent,true);
    }
    void RestoreChat(string rtf){
        chat.Rtf=rtf;chat.SelectionStart=chat.TextLength;chat.ScrollToCaret();
    }
    void TestRender(){
        chat.Clear();
        AddTurn("第一问\n第二行");
        Line("第一段",Ink,false);Line("\n第二段\n",Ink,false);
        AddTurn("接着问");Line("第二答\n",Ink,false);
        string expected="\n你\n第一问\n第二行\n\n栖语\n第一段\n第二段\n\n你\n接着问\n\n栖语\n第二答\n";
        if(chat.Text!=expected)throw new InvalidOperationException("Render mismatch: "+chat.Text.Replace("\n","|"));
        string rtf=chat.Rtf;
        AddTurn("中断");Line("暂时",Ink,false);RestoreChat(rtf);
        if(chat.Text!=expected)throw new InvalidOperationException("Cancelled turn left visible content.");
        Reset();
    }
    void CloseBridge(){
        closing=true;timer.Stop();if(active!=null)active.Abort();
        if(bridge!=null)try{bridge.StandardInput.Close();}catch(Exception){}
    }
    [STAThread] static void Main(string[] args) {
        Application.EnableVisualStyles();Application.SetCompatibleTextRenderingDefault(false);
        string proof=args.Length==2&&args[0]=="--self-test"?args[1]:null;
        Application.Run(new ChatForm(proof));
    }
}
}
