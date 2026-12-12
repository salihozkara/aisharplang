namespace Baseline.Payments;
public interface IHost
{
    [Effect("http.send:Payments")] bool Send(int id, int timeout);
    [Effect("http.send:Audit")] bool Notify(int id, int timeout);
}
public sealed class Api(IHost host)
{
    public bool Pay(int id) => host.Send(id, 30);
    public bool Retry(int id) => host.Send(timeout: 30, id: id);
    public bool Fast(int id) => host.Send(id, 15);
    public bool Audit(int id) => host.Notify(id, 30);
}
