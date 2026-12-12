namespace Baseline.AudioStudio;
public interface IHost
{
    [Effect("db.read:Tracks")] int Track(int clip);
    int Diagnose(int clip);
    int Render(int clip);
}
public sealed class Api(IHost host)
{
    public int Inspect(int clip) => host.Diagnose(clip);
    public int Decode(int clip) => host.Render(clip);
    public int Mix(int clip) => Decode(clip);
    public int Export(int clip) => host.Track(clip) + Mix(clip);
}
