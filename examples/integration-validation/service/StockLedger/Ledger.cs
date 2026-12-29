using Npgsql;

namespace StockLedger;

/// <summary>STOCK-1: stock in a PostgreSQL database that is never sold twice.</summary>
public sealed class Ledger(string connectionString)
{
    public Task CreateAsync() => RunAsync(
        "CREATE TABLE IF NOT EXISTS stock (item text PRIMARY KEY, quantity integer NOT NULL)");

    public Task AddAsync(string item, int quantity) => RunAsync(
        "INSERT INTO stock VALUES (@item, @quantity) ON CONFLICT (item) DO UPDATE SET quantity = stock.quantity + @quantity",
        ("item", item), ("quantity", quantity));

    /// <summary>Takes the quantity and returns true, or changes nothing and returns false.</summary>
    public async Task<bool> TakeAsync(string item, int quantity) => await RunAsync(
        "UPDATE stock SET quantity = quantity - @quantity WHERE item = @item AND quantity >= @quantity",
        ("item", item), ("quantity", quantity)) == 1;

    public async Task<int> CountAsync(string item)
    {
        await using var connection = new NpgsqlConnection(connectionString);
        await connection.OpenAsync();
        await using var command = new NpgsqlCommand("SELECT quantity FROM stock WHERE item = @item", connection);
        command.Parameters.AddWithValue("item", item);
        return (int)(await command.ExecuteScalarAsync() ?? 0);
    }

    private async Task<int> RunAsync(string sql, params (string Name, object Value)[] parameters)
    {
        await using var connection = new NpgsqlConnection(connectionString);
        await connection.OpenAsync();
        await using var command = new NpgsqlCommand(sql, connection);
        foreach (var (name, value) in parameters)
        {
            command.Parameters.AddWithValue(name, value);
        }
        return await command.ExecuteNonQueryAsync();
    }
}
