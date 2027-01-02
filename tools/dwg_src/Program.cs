// DWG 和 DXF 互轉，由 tools/dwg.py 呼叫。參數：來源 目的 [補值檔]
// 補值檔：ACadSharp 3.8.67 讀 DXF 會漏掉的值（屬性字的對齊、填充的島嶼方式、舊式引線的箭頭、多重引線的文字顏色和線的顏色），由 ezdxf 讀出來補回去。
using ACadSharp; using ACadSharp.Entities; using ACadSharp.IO; using ACadSharp.Objects;
var log = new Dictionary<string, int>();
void Note(object s, NotificationEventArgs e) { if (e.NotificationType == NotificationType.None) return; var m = System.Text.RegularExpressions.Regex.Replace(e.Message, @"\b[0-9A-F]+\b", "#"); log[m] = log.GetValueOrDefault(m) + 1; }
static Color Raw(string s) { var v = (uint)int.Parse(s); return (v >> 24) switch { 0xC0 => Color.ByLayer, 0xC1 => Color.ByBlock, 0xC3 => new Color((short)(v & 0xFFFF)), _ => new Color((byte)(v >> 16), (byte)(v >> 8), (byte)v) }; }
static string Back(Color c) => ((int)(c.IsByLayer ? 0xC0000000 : c.IsByBlock ? 0xC1000000 : c.IsTrueColor ? 0xC2000000 | (uint)(c.R << 16 | c.G << 8 | c.B) : 0xC3000000 | (uint)c.Index)).ToString();
bool Dwg(string p) => p.EndsWith(".dwg", StringComparison.OrdinalIgnoreCase);
CadDocument d;
if (Dwg(args[0])) { using var r = new DwgReader(args[0]); r.OnNotification += Note; r.Configuration.KeepUnknownEntities = r.Configuration.KeepUnknownNonGraphicalObjects = true; d = r.Read(); }
else { using var r = new DxfReader(args[0]); r.OnNotification += Note; r.Configuration.KeepUnknownEntities = r.Configuration.KeepUnknownNonGraphicalObjects = true; d = r.Read(); }
// 從 MicroStation（DGN）貼過來的線型，零件全堆在這個字典，常常十幾萬筆，AutoCAD 打 PURGE 也清不掉。ACadSharp 3.8.67 寫不出這些零件（只留下指到空的編號），
// 寫字典又要筆數平方的時間：一張 14 MB、19 萬筆的圖，14 分鐘還沒寫完。線型本身在另外的表裡，不會動到
const string Dgn = "ACAD_DGNLINESTYLECOMP";
if (d.RootDictionary.TryGetEntry(Dgn, out CadDictionary junk)) { var n = junk.Count(); d.RootDictionary.Remove(Dgn, out _); Console.WriteLine($"{n}\tDGN 線型的零件沒有帶過來，那幾種線型在 AutoCAD 可能變成實線"); }
// 會自動更新的字（FIELD）掛在 Civil 3D 的標籤上時，ACadSharp 3.8.67 讀不到標籤，FIELD 就沒有主人，寫 DXF 會整個停掉。主人先算在清單上
if (d.RootDictionary.TryGetEntry("ACAD_FIELDLIST", out FieldList all)) {
    var own = typeof(CadObject).GetProperty("Owner")!.GetSetMethod(true)!;
    all.Fields.RemoveAll(f => f is null);
    foreach (var f in all.Fields) if (f.Owner is null) own.Invoke(f, [all]);
}
foreach (var b in d.BlockRecords)
    foreach (var e in b.Entities.ToList()) {
        if (e is Seqend) b.Entities.Remove(e);   // 讀 DXF 時多出來的結束記號，留著就寫不出 DWG
        else if (e is MText t && t.LineSpacingStyle == 0) t.LineSpacingStyle = LineSpacingStyleType.AtLeast;
        else if (e is Dimension m && m.LineSpacingStyle == 0) m.LineSpacingStyle = LineSpacingStyleType.AtLeast;
    }
if (args.Length > 2)
    foreach (var f in File.ReadLines(args[2]).Select(l => l.Split('|'))) {
        var h = Convert.ToUInt64(f[1], 16);
        if (f[0] == "字" && d.TryGetCadObject(h, out AttributeBase a)) { a.HorizontalAlignment = (TextHorizontalAlignment)short.Parse(f[2]); a.VerticalAlignment = (TextVerticalAlignmentType)short.Parse(f[3]); }
        else if (f[0] == "填" && d.TryGetCadObject(h, out Hatch p)) p.Style = (HatchStyleType)short.Parse(f[2]);
        else if (f[0] == "箭" && d.TryGetCadObject(h, out Leader k)) k.ArrowHeadEnabled = f[2] == "1";
        else if (f[0] == "引" && d.TryGetCadObject(h, out MultiLeader l)) { l.ContextData.TextColor = Raw(f[2]); l.ContextData.BackgroundFillColor = Raw(f[3]); }
        else if (f[0] == "線" && d.TryGetCadObject(h, out MultiLeader q)) q.LineColor = Raw(f[2]);
    }
// 出圖樣式字典的「Normal」：ACadSharp 3.8.67 讀 DXF 只記得它是預設值，沒有放進字典，寫 DWG 時就漏掉，預設值指到不存在的東西
void Real(CadDictionary q, int deep = 0) {
    foreach (var e in q.ToList()) {
        if (e is CadDictionaryWithDefault f && (f.DefaultEntry is null or AcdbPlaceHolder) && !f.EntryNames.Any(n => f[n] == f.DefaultEntry)) { var p = new AcdbPlaceHolder(); f.DefaultEntry = p; f.Remove("Normal", out _); f.Add("Normal", p); }
        else if (e is CadDictionary c && deep < 8) Real(c, deep + 1);
    }
}
if (Dwg(args[1])) Real(d.RootDictionary);
if (Dwg(args[1])) { d.Header.Version = ACadVersion.AC1032; using var w = new DwgWriter(args[1], d); w.OnNotification += Note; w.Write(); }
else {
    if (d.Header.Version < ACadVersion.AC1015) d.Header.Version = ACadVersion.AC1015;   // R13、R14 的 DXF，讀寫程式存的時候一律升成 2000；一開始就升，後面改圖才留得住原文
    using (var w = new DxfWriter(args[1], d, false)) { w.OnNotification += Note; w.Write(); }
    // ACadSharp 3.8.67 寫 DXF 時，多重引線的線一律寫成「隨圖塊」。照讀進來的顏色改回去
    var line = d.BlockRecords.SelectMany(b => b.Entities.OfType<MultiLeader>()).Where(l => !l.LineColor.IsByBlock).ToDictionary(l => l.Handle.ToString("X"), l => Back(l.LineColor));
    if (line.Count > 0) {
        var one = System.Text.Encoding.Latin1; var tmp = args[1] + ".tmp";   // 一個位元組對一個字，別的內容不會動到
        using (var i = new StreamReader(args[1], one)) using (var o = new StreamWriter(tmp, false, one)) {
            string? c, v; string h = ""; bool on = false, body = false;
            while ((c = i.ReadLine()) != null && (v = i.ReadLine()) != null) {
                var k = c.Trim();
                if (k == "0") { on = v == "MULTILEADER"; body = false; h = ""; }
                else if (on && k == "5" && h == "") h = v.Trim();
                else if (on && k == "301") body = true;   // 內容那一段結束，後面才是整條引線的設定
                else if (body && k == "91" && line.TryGetValue(h, out var raw)) { v = raw; body = false; }
                o.Write(c); o.Write("\r\n"); o.Write(v); o.Write("\r\n");
            }
        }
        File.Move(tmp, args[1], true);
    }
}
foreach (var k in log.OrderByDescending(x => x.Value)) Console.WriteLine($"{k.Value}\t{k.Key}");
