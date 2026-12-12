namespace Baseline.ThumbnailWorkers;
public interface IHost
{
    [Effect("queue.pull:Thumbnails")] int Pull(int worker, int batchSize);
    [Effect("queue.pull:Thumbnails")] int Resume(int batchSize, int worker);
    [Effect("queue.pull:Captions")] int Fetch(int worker, int batchSize);
}
public sealed class Api(IHost host)
{
    public int Start(int worker) => host.Pull(worker, 8);
    public int Preview(int worker) => host.Pull(worker, 2);
    public int Refill(int worker) => host.Resume(worker: worker, batchSize: 8) + host.Pull(8, 8);
    public int Captions(int worker) => host.Fetch(worker, 8);
}
