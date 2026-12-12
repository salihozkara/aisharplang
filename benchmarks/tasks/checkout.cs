namespace Baseline.CheckoutFlow;
public interface IHost
{
    [Effect("db.read:Orders")] int Read(int id);
    int Probe(int id);
    int Ping(int id);
}
public sealed class Api(IHost host)
{
    public int GetOrder(int id) => host.Read(id);
    public int Evaluate(int id) => host.Probe(id);
    public int Checkout(int id) => GetOrder(id) + Evaluate(id);
    public int Health(int id) => host.Ping(id);
}
