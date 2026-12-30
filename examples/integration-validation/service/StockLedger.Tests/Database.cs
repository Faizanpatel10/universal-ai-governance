using DotNet.Testcontainers.Builders;
using DotNet.Testcontainers.Containers;
using DotNet.Testcontainers.Images;
using Npgsql;
using Xunit;

namespace StockLedger.Tests;

/// <summary>One disposable PostgreSQL 19 server for the tests of a class.</summary>
public sealed class Database : IAsyncLifetime
{
    public const int Port = 5432;
    private readonly string password = Guid.NewGuid().ToString("N"); // of this container only
    private readonly IContainer container;

    public Database() => container = Server(TimeSpan.FromSeconds(60))
        .WithEnvironment("POSTGRES_PASSWORD", password)
        .Build();

    public int PublishedPort => container.GetMappedPublicPort(Port);

    public string ConnectionString => new NpgsqlConnectionStringBuilder
    {
        Host = container.Hostname,
        Port = PublishedPort,
        Username = "postgres",
        Password = password,
        Timeout = 5,
    }.ConnectionString;

    /// <summary>The pinned image, already on this machine, on a free port of the loopback interface.</summary>
    public static ContainerBuilder Server(TimeSpan limit) => new ContainerBuilder(
            "cgr.dev/chainguard/postgres@sha256:9d61bccf8e7292b5070963cef86789c34e0e0528fb8979fdc2e83a3a41ccb9d9")
        .WithImagePullPolicy(PullPolicy.Never)
        .WithLabel("uag.run", Environment.GetEnvironmentVariable("UAG_RUN") ?? "none")
        .WithPortBinding(Port, true)
        .WithCreateParameterModifier(parameters =>
        {
            foreach (var binding in parameters.HostConfig!.PortBindings.Values.SelectMany(bindings => bindings))
            {
                binding.HostIP = "127.0.0.1";
            }
        })
        // Over TCP: the server that the image starts to initialize itself listens on a socket file only.
        .WithWaitStrategy(Wait.ForUnixContainer().UntilCommandIsCompleted(
            ["pg_isready", "--host=127.0.0.1", "--username=postgres"], wait => wait.WithTimeout(limit)));

    public Task InitializeAsync() => container.StartAsync();

    public Task DisposeAsync() => container.DisposeAsync().AsTask();
}
