from django.urls import reverse


def test_password_error_has_one_accessible_target_and_visibility_control(client, db):
    response = client.post(
        reverse("accounts:signup"),
        {
            "email": "person@example.com",
            "password1": "Cedar!River-Route-48",
            "password2": "Different!River-Route-48",
        },
    )
    assert response.status_code == 200
    assert response.content.count(b'id="id_password2_error"') == 1
    assert b'aria-controls="id_password1"' in response.content
    assert b'aria-controls="id_password2"' in response.content
    assert b'minlength="8"' in response.content
    assert b'aria-invalid="true"' in response.content


def test_submit_loader_keeps_announcement_outside_the_busy_form(client):
    response = client.get(reverse("accounts:login"))
    html = response.content.decode()
    assert html.index("data-button-loader") < html.index("</form>")
    assert html.index("data-submit-status") > html.index("</form>")
    assert 'role="status"' in html
    assert "data-submit-label" in html
