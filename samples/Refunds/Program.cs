using AISharp.Generated.Refunds;

var host = new DemoHost();
var refunds = new Api(host);
foreach (var id in new[] { 7, 8 })
    Console.WriteLine($"refund({id}) = {refunds.Refund(id)}");

sealed class DemoHost : IHost
{
    public Order ReadOrder(int id) => new(id, Paid: id == 7);

    public bool PostRefund(int id, int timeout)
    {
        Console.WriteLine($"PostRefund(id={id}, timeout={timeout})");
        return true;
    }
}
