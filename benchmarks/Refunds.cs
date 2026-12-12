namespace Baseline.Refunds;

public sealed record Order(int Id, bool Paid);

public interface IHost
{
    Order ReadOrder(int id);
    bool PostRefund(int id, int timeout);
}

public sealed class Api(IHost host)
{
    public bool Eligible(Order order) => order.Paid;
    public bool Submit(int id) => host.PostRefund(id, 30);
    public bool Refund(int id) => Eligible(host.ReadOrder(id)) && Submit(id);
}
