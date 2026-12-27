// DWG 和 DXF 互轉，由 tools/dwg.py 呼叫。參數：來源 目的 [補值檔]
// 補值檔：ACadSharp 3.8.67 讀 DXF 會漏掉的值（屬性字的對齊、填充的島嶼方式、舊式引線的箭頭、多重引線的文字顏色），由 ezdxf 讀出來補回去。
using ACadSharp; using ACadSharp.Entities; using ACadSharp.IO;
var log = new Dictionary<string, int>();
void Note(object s, NotificationEventArgs e) { if (e.NotificationType == NotificationType.None) return; var m = System.Text.RegularExpressions.Regex.Replace(e.Message, @"\b[0-9A-F]+\b", "#"); log[m] = log.GetValueOrDefault(m) + 1; }
static Color Raw(string s) { var v = (uint)int.Parse(s); return (v >> 24) switch { 0xC0 => Color.ByLayer, 0xC1 => Color.ByBlock, 0xC3 => new Color((short)(v & 0xFFFF)), _ => new Color((byte)(v >> 16), (byte)(v >> 8), (byte)v) }; }
bool Dwg(string p) => p.EndsWith(".dwg", StringComparison.OrdinalIgnoreCase);
CadDocument d;
if (Dwg(args[0])) { using var r = new DwgReader(args[0]); r.OnNotification += Note; r.Configuration.KeepUnknownEntities = r.Configuration.KeepUnknownNonGraphicalObjects = true; d = r.Read(); }
else { using var r = new DxfReader(args[0]); r.OnNotification += Note; r.Configuration.KeepUnknownEntities = r.Configuration.KeepUnknownNonGraphicalObjects = true; d = r.Read(); }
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
    }
if (Dwg(args[1])) { d.Header.Version = ACadVersion.AC1032; using var w = new DwgWriter(args[1], d); w.OnNotification += Note; w.Write(); }
else { using var w = new DxfWriter(args[1], d, false); w.OnNotification += Note; w.Write(); }
foreach (var k in log.OrderByDescending(x => x.Value)) Console.WriteLine($"{k.Value}\t{k.Key}");
