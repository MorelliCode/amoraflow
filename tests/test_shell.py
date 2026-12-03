def test_shell_links_stylesheet_and_scripts(client):
    body = client.get("/produtos/").content.decode()
    for asset in (
        "/static/css/app.css",
        "/static/vendor/htmx.min.js",
        "/static/vendor/alpine.min.js",
    ):
        assert asset in body
