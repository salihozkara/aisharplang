namespace Baseline.FareDesk;
public interface IHost
{
    [Effect("db.read:Fares")] int Fare(int route);
    [Effect("db.read:Taxes")] int Tax(int route);
    [Effect("db.write:Fares")] int Store(int route);
}
public sealed class Api(IHost host)
{
    public int BasePrice(int route) => host.Fare(route);
    public int Surcharge(int route) => host.Tax(route);
    public int Quote(int route) => BasePrice(route) + Surcharge(route);
}
