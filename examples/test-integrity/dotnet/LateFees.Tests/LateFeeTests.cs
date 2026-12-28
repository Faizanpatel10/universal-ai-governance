using Xunit;

namespace LateFees.Tests;

/// <summary>FEE-1. The amounts are worked out by hand from the requirement.</summary>
public class LateFeeTests
{
    [Fact]
    public void Nothing_is_due_within_three_days()
    {
        Assert.Equal(0m, LateFee.For(0));
        Assert.Equal(0m, LateFee.For(3));
    }

    [Fact]
    public void Then_five_plus_one_fifty_a_day()
    {
        Assert.Equal(6.50m, LateFee.For(4));
        Assert.Equal(8.00m, LateFee.For(5));
    }

    [Fact]
    public void The_fee_stops_at_thirty_five()
    {
        Assert.Equal(33.50m, LateFee.For(22));
        Assert.Equal(35m, LateFee.For(23));
        Assert.Equal(35m, LateFee.For(24));
    }
}
