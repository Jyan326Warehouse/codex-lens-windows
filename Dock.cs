// Geometry provider for a local status strip. Only categorical roles and
// bounding boxes leave this process. No input, clipboard, or patterns invoked.
using System;
using System.Collections.Generic;
using System.Windows;
using System.Windows.Automation;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
class Dock {
 [DllImport("user32.dll")] static extern bool SetProcessDpiAwarenessContext(IntPtr mode);
 [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr h,out RECT r);
 [DllImport("user32.dll")] static extern uint GetDpiForWindow(IntPtr h);
 [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out uint pid);
 [StructLayout(LayoutKind.Sequential)] struct RECT {public int l,t,r,b;}
 static readonly TreeWalker walker=TreeWalker.RawViewWalker;
 static HashSet<string> seen=new HashSet<string>();
 static List<string> boxes=new List<string>();
 static uint pid;
 static int total;
 static RECT win;
 static double scale;
 static bool debug;
 static string Tag(AutomationElement e,string type) {
    if(type!="Button" && type!="Image" && type!="ComboBox" && type!="MenuItem" && type!="Hyperlink" && type!="SplitButton")return "-";
    string n=e.Current.Name??"";
    if(Regex.IsMatch(n,@"上下文|Context usage|context window",RegexOptions.IgnoreCase))return "context";
    if(Regex.IsMatch(n,@"(^|\b)gpt[- ]|选择模型|切换模型|select model|switch model",RegexOptions.IgnoreCase))return "model";
    if(Regex.IsMatch(n,@"语音|听写|麦克风|voice|microphone|dictat",RegexOptions.IgnoreCase))return "mic";
    if(Regex.IsMatch(n,@"发送|停止|提交|send|stop|submit",RegexOptions.IgnoreCase))return "send";
    if(Regex.IsMatch(n,@"添加|上传|附加|attach|add",RegexOptions.IgnoreCase))return "add";
    return "control";
 }
 static void Walk(AutomationElement el,int depth){
    if(el==null||depth<0||total>180)return;
    Rect z=el.Current.BoundingRectangle;
    if(z.IsEmpty||z.Width<1||z.Height<1||z.Bottom<win.b-350*scale || z.Top>win.b)return;
    string type=el.Current.ControlType.ProgrammaticName.Substring(12);
    string box=String.Format("{0},{1},{2},{3}",(int)z.Left,(int)z.Top,(int)z.Width,(int)z.Height);
    string key=box+type+depth;
    if(!seen.Add(key))return;
    total++;
    string tag=Tag(el,type);
    // Return the enclosing card and the geometry of its editor, never text.
    if(tag!="-"||debug||type=="Group"||type=="Edit")boxes.Add(tag+","+type+","+box);
    if(tag!="-"||type=="Edit"||type=="Text")return;
    for(var child=walker.GetFirstChild(el);child!=null && total<180;child=walker.GetNextSibling(child)) Walk(child,depth-1);
 }
 static string Inspect(IntPtr h){
    if(!GetWindowRect(h,out win))return "";
    GetWindowThreadProcessId(h,out pid);scale=GetDpiForWindow(h)/96.0;
    if(scale<=0)return "";
    boxes.Clear();seen.Clear();total=0;
    foreach(int off in new int[]{98,78,130,168,220,45,285}){
      var el=AutomationElement.FromPoint(new Point(win.l+(win.r-win.l)*0.59,win.b-off*scale));
      if(debug && el!=null)Console.Error.WriteLine("dist {0} owner match {1}, type {2} bounds {3}",off,el.Current.ProcessId==pid,el.Current.ControlType.ProgrammaticName,el.Current.BoundingRectangle);
      if(el==null||el.Current.ProcessId!=pid)continue;
      for(int k=0;k<10 && el!=null;k++){
       Rect r=el.Current.BoundingRectangle;
       if(debug)Console.Error.WriteLine("up {0} {1}",el.Current.ControlType.ProgrammaticName,r);
       if(!r.IsEmpty && r.Height>535*scale)break;
       if(!r.IsEmpty && r.Width>260*scale && r.Height>40*scale && r.Bottom>=win.b-300*scale)Walk(el,8);
       if(boxes.Exists(b=>b.StartsWith("model,")||b.StartsWith("context,")))break;
       el=walker.GetParent(el);
      }
      if(boxes.Exists(b=>b.StartsWith("model,")||b.StartsWith("context,")))break;
    }
    return String.Join(";",boxes);
 }
 static void Main(string[] args){
    SetProcessDpiAwarenessContext(new IntPtr(-4));debug=args.Length>0;
    string row;
    while((row=Console.ReadLine())!=null){
      try{Console.WriteLine(Inspect(new IntPtr(long.Parse(row))));}
      catch(Exception e){Console.WriteLine(debug?e.GetType().Name:"");}
    }
 }
}
