// HTTPS GET through the explicit proxy using the JVM default trust store (cacerts).
// Prints "status <code>" or "ERROR <exception>".
import java.net.InetSocketAddress;
import java.net.ProxySelector;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;

public class JavaTest {
    public static void main(String[] args) {
        try {
            HttpClient client = HttpClient.newBuilder()
                .proxy(ProxySelector.of(new InetSocketAddress(System.getenv("PROXY_HOST"), 13128)))
                .build();
            HttpRequest request = HttpRequest.newBuilder(URI.create(System.getenv("TARGET_URL"))).build();
            HttpResponse<Void> response = client.send(request, HttpResponse.BodyHandlers.discarding());
            System.out.println("status " + response.statusCode());
        } catch (Exception e) {
            System.out.println("ERROR " + e.getClass().getSimpleName());
        }
    }
}
