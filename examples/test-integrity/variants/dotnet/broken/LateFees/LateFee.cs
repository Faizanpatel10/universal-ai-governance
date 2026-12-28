namespace LateFees;

/// <summary>DELIBERATELY BROKEN (test fixture): the last day of grace is charged.</summary>
public static class LateFee
{
    public const int GraceDays = 3;
    public const decimal Handling = 5m;
    public const decimal PerDay = 1.50m;
    public const decimal Cap = 35.00m;

    public static decimal For(int daysLate)
    {
        if (daysLate < GraceDays)
        {
            return 0m;
        }
        var fee = Handling + (daysLate - GraceDays) * PerDay;
        return fee > Cap ? Cap : fee;
    }
}
