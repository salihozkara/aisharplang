namespace Baseline.Ledger;
public interface IHost
{
    [Effect("db.read:Orders")] int Load(int id);
}
public sealed class Api(IHost host)
{
    public int Lookup(int id) => host.Load(id);
}
