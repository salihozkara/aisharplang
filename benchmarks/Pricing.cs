namespace Baseline.Pricing;

public sealed record Line(decimal Quantity, decimal UnitPrice);

public sealed class Api
{
    public decimal Total(Line line) => line.Quantity * line.UnitPrice;
    public decimal Discount(decimal amount) => amount >= 100m ? amount * 0.9m : amount;
}
