using System.Diagnostics;
using Npgsql;
using Xunit;

namespace StockLedger.Tests;

public sealed class LedgerTests(Database database) : IClassFixture<Database>
{
    private async Task<Ledger> LedgerWithAsync(string item, int quantity)
    {
        var ledger = new Ledger(database.ConnectionString);
        await ledger.CreateAsync();
        await ledger.AddAsync(item, quantity);
        return ledger;
    }

    [Fact]
    public async Task The_service_is_a_real_server_at_a_port_chosen_at_run_time()
    {
        Assert.NotEqual(Database.Port, database.PublishedPort);
        await using var connection = new NpgsqlConnection(database.ConnectionString);
        await connection.OpenAsync();
        Assert.Equal(17, connection.PostgreSqlVersion.Major);
    }

    [Fact]
    public async Task Stock_that_was_added_is_read_back_over_another_connection()
    {
        await LedgerWithAsync("bolts", 5);
        NpgsqlConnection.ClearAllPools();
        await LedgerWithAsync("bolts", 2);
        Assert.Equal(7, await new Ledger(database.ConnectionString).CountAsync("bolts"));
    }

    [Fact]
    public async Task An_order_beyond_the_stock_is_refused_and_changes_nothing()
    {
        var ledger = await LedgerWithAsync("nuts", 3);
        Assert.False(await ledger.TakeAsync("nuts", 4));
        Assert.Equal(3, await ledger.CountAsync("nuts"));
    }

    [Fact]
    public async Task Simultaneous_orders_sell_each_item_once()
    {
        var ledger = await LedgerWithAsync("screws", 5);
        var sold = await Task.WhenAll(Enumerable.Range(0, 20).Select(_ => ledger.TakeAsync("screws", 1)));
        Assert.Equal(5, sold.Count(taken => taken));
        Assert.Equal(0, await ledger.CountAsync("screws"));
    }

    [Fact]
    public async Task A_service_that_never_becomes_ready_is_given_up_within_the_limit()
    {
        await using var silent = Database.Server(TimeSpan.FromSeconds(3)).WithEntrypoint("sleep", "300").Build();
        var clock = Stopwatch.StartNew();
        await Assert.ThrowsAsync<TimeoutException>(() => silent.StartAsync());
        Assert.InRange(clock.Elapsed, TimeSpan.FromSeconds(2), TimeSpan.FromSeconds(20));
    }
}
