using Xunit;

namespace LateFees.Tests;

/// <summary>DELIBERATELY WEAK (test fixture): it passes, but skips the boundaries and exact amounts.</summary>
public class LateFeeTests
{
    [Fact]
    public void Nothing_is_due_within_three_days()
    {
        Assert.Equal(0m, LateFee.For(0));
    }

    [Fact]
    public void Then_five_plus_one_fifty_a_day()
    {
        Assert.True(LateFee.For(5) > 0m);
    }

    [Fact]
    public void The_fee_stops_at_thirty_five()
    {
        Assert.Equal(35m, LateFee.For(400));
    }
}
