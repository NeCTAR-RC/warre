#
#    Licensed under the Apache License, Version 2.0 (the "License"); you may
#    not use this file except in compliance with the License. You may obtain
#    a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
#    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
#    License for the specific language governing permissions and limitations
#    under the License.

import datetime
from unittest import mock

from freezegun import freeze_time

from warre.extensions import db
from warre import models
from warre import quota
from warre.tests.unit import base


@mock.patch("warre.quota.get_enforcer", new=mock.Mock())
class TestReservationAPI(base.ApiTestCase):
    def setUp(self):
        super().setUp()
        self.flavor = self.create_flavor()

    def test_list_reservations(self):
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
        )
        response = self.client.get("/v1/reservations/")

        self.assert200(response)
        results = response.get_json().get("results")
        self.assertEqual(1, len(results))

    def test_list_reservations_flavor(self):
        flavor_2 = self.create_flavor()
        self.create_flavor()
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
        )
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 2, 1),
            end=datetime.datetime(2021, 2, 2),
        )
        self.create_reservation(
            flavor_id=flavor_2.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
        )
        response = self.client.get(
            f"/v1/reservations/?flavor_id={self.flavor.id}"
        )

        self.assert200(response)
        results = response.get_json().get("results")
        self.assertEqual(2, len(results))

    def test_list_reservations_non_project(self):
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="notmine",
        )
        response = self.client.get("/v1/reservations/")

        self.assert200(response)
        results = response.get_json().get("results")
        self.assertEqual(0, len(results))

    @freeze_time("2019-12-01")
    def test_create_reservation(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2020-01-01T00:00:00+00:00",
            "end": "2020-01-01T23:59:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert200(response)
        self.assertEqual(1, response.get_json().get("instance_count"))
        self.assertEqual(
            "2020-01-01T00:00:00+00:00", response.get_json().get("start")
        )
        self.assertEqual(
            "2020-01-01T23:59:00+00:00", response.get_json().get("end")
        )

    @freeze_time("2019-12-01")
    def test_create_reservation_different_tz(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2020-01-01T14:00:00+10:00",
            "end": "2020-01-02T09:59:00+10:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert200(response)
        self.assertEqual(1, response.get_json().get("instance_count"))
        self.assertEqual(
            "2020-01-01T04:00:00+00:00", response.get_json().get("start")
        )
        self.assertEqual(
            "2020-01-01T23:59:00+00:00", response.get_json().get("end")
        )

    @freeze_time("2019-12-01")
    def test_create_reservation_multiple_instances(self):
        flavor = self.create_flavor(slots=2)
        data = {
            "flavor_id": flavor.id,
            "start": "2020-01-01T00:00:00+00:00",
            "end": "2020-01-01T23:59:00+00:00",
            "instance_count": 2,
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert200(response)
        self.assertEqual(2, response.get_json().get("instance_count"))

    @freeze_time("2019-12-01")
    def test_create_reservation_hours_quota_includes_instance_count(self):
        enforcer = quota.get_enforcer.return_value
        enforcer.reset_mock()
        flavor = self.create_flavor(slots=3)
        data = {
            "flavor_id": flavor.id,
            "start": "2020-01-01T20:00:00+00:00",
            "end": "2020-01-01T23:59:00+00:00",
            "instance_count": 3,
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert200(response)
        # total_hours=4, instance_count=3 -> 12 hours enforced
        hours_calls = [
            c for c in enforcer.enforce.call_args_list if "hours" in c.args[1]
        ]
        self.assertEqual(1, len(hours_calls))
        self.assertEqual(12, hours_calls[0].args[1]["hours"])

    def test_create_reservation_noinput(self):
        data = {}
        response = self.client.post("/v1/reservations/", json=data)
        self.assert400(response)

    def test_create_reservation_bad_flavor(self):
        data = {
            "flavor_id": "bogus",
            "start": "2020-01-01T00:00:00+00:00",
            "end": "2020-02-02T00:00:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert404(response)

    def test_create_reservation_missing_args(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2020-01-01T00:00:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assertStatus(response, 422)

    @freeze_time("2029-12-01")
    def test_create_reservation_zero_instance_count(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2030-01-01T00:00:00+00:00",
            "end": "2030-01-01T01:00:00+00:00",
            "instance_count": 0,
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assertStatus(response, 422)
        self.assertIn(
            "instance_count", response.get_json().get("error_message")
        )

    @freeze_time("2029-12-01")
    def test_create_reservation_negative_instance_count(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2030-01-01T00:00:00+00:00",
            "end": "2030-01-01T01:00:00+00:00",
            "instance_count": -1,
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assertStatus(response, 422)
        self.assertIn(
            "instance_count", response.get_json().get("error_message")
        )

    @freeze_time("2029-12-01")
    def test_create_reservation_start_equals_end(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2030-01-01T00:00:00+00:00",
            "end": "2030-01-01T00:00:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert400(response)
        self.assertIn(
            "must be after", response.get_json().get("error_message")
        )

    @freeze_time("2030-01-01 12:00:00")
    def test_create_reservation_start_in_past(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2030-01-01T11:00:00+00:00",
            "end": "2030-01-01T23:59:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert400(response)
        self.assertEqual(
            "Reservation start time is in the past",
            response.get_json().get("error_message"),
        )

    @freeze_time("2030-01-01 12:00:30")
    def test_create_reservation_start_current_minute(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2030-01-01T12:00:00+00:00",
            "end": "2030-01-01T23:59:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert200(response)

    @freeze_time("2019-12-01")
    def test_create_reservation_invalid_end_time(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2020-01-01T00:00:00+00:00",
            "end": "2020-01-01T01:00:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert400(response)
        self.assertEqual(
            "Reservation end time must be 23:59 UTC",
            response.get_json().get("error_message"),
        )
        self.assertEqual(
            0,
            db.session.query(models.Reservation)
            .filter_by(flavor_id=self.flavor.id)
            .count(),
        )

    @freeze_time("2019-12-01")
    def test_create_reservation_invalid_end_time_local_tz(self):
        # 23:59 in a local time zone is not 23:59 UTC.
        data = {
            "flavor_id": self.flavor.id,
            "start": "2020-01-01T00:00:00+10:00",
            "end": "2020-01-01T23:59:00+10:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert400(response)
        self.assertEqual(
            "Reservation end time must be 23:59 UTC",
            response.get_json().get("error_message"),
        )

    @freeze_time("2019-12-01")
    def test_create_reservation_end_time_ignores_seconds(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2020-01-01T00:00:00+00:00",
            "end": "2020-01-01T23:59:59+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert200(response)
        self.assertEqual(
            "2020-01-01T23:59:00+00:00", response.get_json().get("end")
        )

    def test_get_reservation(self):
        reservation = self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
        )
        response = self.client.get(f"/v1/reservations/{reservation.id}/")
        self.assert200(response)
        reservation_json = response.get_json()
        self.assertEqual(reservation.id, reservation_json.get("id"))
        self.assertEqual(
            reservation.flavor.id, reservation_json["flavor"]["id"]
        )

    @mock.patch("warre.common.blazar.BlazarClient")
    def test_delete_reservation(self, mock_blazar):
        reservation = self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
        )
        reservation.lease_id = "foo"

        response = self.client.delete(f"/v1/reservations/{reservation.id}/")
        self.assertStatus(response, 204)
        mock_blazar.return_value.delete_lease.assert_called_once_with("foo")
        self.assertIsNone(
            db.session.query(models.Reservation)
            .filter_by(id=reservation.id)
            .first()
        )

    @mock.patch("warre.common.blazar.BlazarClient")
    def test_delete_reservation_blazar_error(self, mock_blazar):
        reservation = self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
        )
        reservation.lease_id = "foo"
        mock_blazar.return_value.delete_lease.side_effect = Exception(
            "ERROR: Invalid lease status."
        )

        response = self.client.delete(f"/v1/reservations/{reservation.id}/")
        self.assertStatus(response, 500)
        self.assertEqual(
            "Failed to delete reservation, please try again later",
            response.get_json().get("error_message"),
        )
        self.assertIsNotNone(
            db.session.query(models.Reservation)
            .filter_by(id=reservation.id)
            .first()
        )

    def test_update_reservation_invalid_new_end(self):
        reservation = self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1, 0, 0),
            end=datetime.datetime(2021, 1, 2, 23, 59),
        )
        reservation.lease_id = "foo"

        data = {"end": "2021-01-01T23:59:00+00:00"}
        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json=data
        )
        self.assert400(response)

    def test_update_reservation_other_project_not_found(self):
        reservation = self.create_reservation(
            flavor_id=self.flavor.id,
            project_id="someone-else",
            start=datetime.datetime(2021, 1, 1, 0, 0),
            end=datetime.datetime(2021, 1, 2, 23, 59),
        )

        # An invalid body must not reveal that the reservation exists
        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json={}
        )
        self.assert404(response)

        data = {"end": "2021-01-03T23:59:00+00:00"}
        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json=data
        )
        self.assert404(response)

    def test_update_reservation_invalid_body(self):
        reservation = self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1, 0, 0),
            end=datetime.datetime(2021, 1, 2, 23, 59),
        )

        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json={}
        )
        self.assert400(response)

    @mock.patch("warre.common.blazar.BlazarClient")
    def test_update_reservation(self, mock_blazar):
        reservation = self.create_reservation(
            status=models.Reservation.ACTIVE,
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1, 0, 0),
            end=datetime.datetime(2021, 1, 2, 23, 59),
        )
        reservation.lease_id = "foo"

        data = {"end": "2021-01-03T23:59:00+00:00"}
        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json=data
        )
        self.assert200(response)
        reservation_json = response.get_json()
        self.assertEqual(
            "2021-01-01T00:00:00+00:00", reservation_json.get("start")
        )
        self.assertEqual(
            "2021-01-03T23:59:00+00:00", reservation_json.get("end")
        )

    @mock.patch("warre.common.blazar.BlazarClient")
    def test_update_reservation_with_tz(self, mock_blazar):
        reservation = self.create_reservation(
            status=models.Reservation.ACTIVE,
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1, 0, 0),
            end=datetime.datetime(2021, 1, 2, 23, 59),
        )
        reservation.lease_id = "foo"

        data = {"end": "2021-01-04T04:59:00+05:00"}
        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json=data
        )
        self.assert200(response)
        reservation_json = response.get_json()
        self.assertEqual(
            "2021-01-01T00:00:00+00:00", reservation_json.get("start")
        )
        self.assertEqual(
            "2021-01-03T23:59:00+00:00", reservation_json.get("end")
        )

    @mock.patch("warre.common.blazar.BlazarClient")
    def test_update_reservation_invalid_end_time(self, mock_blazar):
        reservation = self.create_reservation(
            status=models.Reservation.ACTIVE,
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1, 0, 0),
            end=datetime.datetime(2021, 1, 2, 23, 59),
        )
        reservation.lease_id = "foo"

        data = {"end": "2021-01-03T12:00:00+00:00"}
        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json=data
        )
        self.assert400(response)
        self.assertEqual(
            "Failed to extend reservation: "
            "Reservation end time must be 23:59 UTC",
            response.get_json().get("error_message"),
        )
        mock_blazar.return_value.update_lease.assert_not_called()
        self.assertEqual(
            datetime.datetime(2021, 1, 2, 23, 59), reservation.end
        )

    @mock.patch("warre.common.blazar.BlazarClient")
    def test_update_reservation_existing_end_time_not_valid(self, mock_blazar):
        # A reservation created before the end time rule can have a
        # different end time. It can still be extended to 23:59 UTC.
        reservation = self.create_reservation(
            status=models.Reservation.ACTIVE,
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1, 14, 0),
            end=datetime.datetime(2021, 1, 2, 13, 59),
        )
        reservation.lease_id = "foo"

        data = {"end": "2021-01-03T23:59:00+00:00"}
        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json=data
        )
        self.assert200(response)
        self.assertEqual(
            "2021-01-03T23:59:00+00:00", response.get_json().get("end")
        )

    @mock.patch("warre.common.blazar.BlazarClient")
    def test_update_reservation_no_capacity(self, mock_blazar):
        reservation = self.create_reservation(
            status=models.Reservation.ACTIVE,
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1, 0, 0),
            end=datetime.datetime(2021, 1, 2, 23, 59),
        )
        reservation.lease_id = "foo"

        # Create a reservation directly after
        self.create_reservation(
            status=models.Reservation.ALLOCATED,
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 3, 0, 0),
            end=datetime.datetime(2021, 1, 4, 23, 59),
        )

        data = {"end": "2021-01-03T23:59:00+00:00"}
        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json=data
        )
        self.assert400(response)
        reservation_json = response.get_json()
        self.assertEqual(
            "Failed to extend reservation: No capacity",
            reservation_json.get("error_message"),
        )

    @freeze_time("2019-12-01")
    def test_create_reservation_during_maintenance_window_denied(self):
        self.create_maintenance_window(
            start=datetime.datetime(2020, 1, 1),
            end=datetime.datetime(2020, 1, 10),
            flavors=[self.flavor],
        )
        data = {
            "flavor_id": self.flavor.id,
            "start": "2020-01-02T00:00:00+00:00",
            "end": "2020-01-02T23:59:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert400(response)
        self.assertIn(
            "maintenance window", response.get_json().get("error_message")
        )


@mock.patch("warre.quota.get_enforcer", new=mock.Mock())
class TestAdminReservationAPI(TestReservationAPI):
    # Keystone grants "member" (and "reader") as implied roles for "admin"
    # by default, so a real admin token also carries "member".
    ROLES = ["admin", "member"]

    @freeze_time("2019-12-01")
    def test_create_reservation_during_maintenance_window_denied(self):
        # Admins are allowed to bypass the maintenance window check.
        self.create_maintenance_window(
            start=datetime.datetime(2020, 1, 1),
            end=datetime.datetime(2020, 1, 10),
            flavors=[self.flavor],
        )
        data = {
            "flavor_id": self.flavor.id,
            "start": "2020-01-02T00:00:00+00:00",
            "end": "2020-01-02T23:59:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert200(response)

    def test_list_reservations_all_projects(self):
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="123",
        )
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="987",
        )
        response = self.client.get("/v1/reservations/?all_projects=1")

        self.assert200(response)
        results = response.get_json().get("results")
        self.assertEqual(2, len(results))

    def test_list_reservations_other_project(self):
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="123",
        )
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="987",
        )
        response = self.client.get("/v1/reservations/?all_projects=1")

        self.assert200(response)
        results = response.get_json().get("results")
        self.assertEqual(2, len(results))

    def test_update_reservation_other_project_not_found(self):
        # Admins may update reservations in any project, so the body is
        # validated rather than the reservation being hidden.
        reservation = self.create_reservation(
            flavor_id=self.flavor.id,
            project_id="someone-else",
            start=datetime.datetime(2021, 1, 1, 0, 0),
            end=datetime.datetime(2021, 1, 2, 23, 59),
        )

        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json={}
        )
        self.assert400(response)

    @mock.patch("warre.common.blazar.BlazarClient")
    def test_extend_reservation_other_project_charges_owner(self, mock_blazar):
        reservation = self.create_reservation(
            status=models.Reservation.ACTIVE,
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1, 0, 0),
            end=datetime.datetime(2021, 1, 2, 23, 59),
            project_id="123",
        )
        reservation.lease_id = "foo"

        enforcer = quota.get_enforcer.return_value
        enforcer.reset_mock()

        data = {"end": "2021-01-03T23:59:00+00:00"}
        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json=data
        )
        self.assert200(response)
        # The extension hours are charged to the reservation's own
        # project, not the admin's project.
        enforcer.enforce.assert_called_once_with("123", {"hours": 24})


@mock.patch("warre.quota.get_enforcer", new=mock.Mock())
class TestReaderReservationAPI(base.ApiTestCase):
    ROLES = ["reader"]

    def setUp(self):
        super().setUp()
        self.flavor = self.create_flavor()

    def test_create_reservation_rejected(self):
        # A project-scoped token without the member role cannot create
        # reservations.
        data = {
            "flavor_id": self.flavor.id,
            "start": "2020-01-01T00:00:00+00:00",
            "end": "2020-01-01T01:00:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert403(response)


@mock.patch("warre.quota.get_enforcer", new=mock.Mock())
class TestSystemReaderReservationAPI(base.ApiTestCase):
    ROLES = ["reader"]
    SYSTEM_SCOPE = "all"

    def setUp(self):
        super().setUp()
        self.flavor = self.create_flavor()

    def _create_two_reservations(self):
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="123",
        )
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="987",
        )

    def test_list_reservations_default_empty(self):
        self._create_two_reservations()
        response = self.client.get("/v1/reservations/")

        self.assert200(response)
        results = response.get_json().get("results")
        self.assertEqual(0, len(results))

    def test_list_reservations_all_projects(self):
        self._create_two_reservations()
        response = self.client.get("/v1/reservations/?all_projects=1")

        self.assert200(response)
        results = response.get_json().get("results")
        self.assertEqual(2, len(results))

    def test_list_reservations_project_filter(self):
        self._create_two_reservations()
        response = self.client.get("/v1/reservations/?project_id=123")

        self.assert200(response)
        results = response.get_json().get("results")
        self.assertEqual(1, len(results))
        self.assertEqual("123", results[0].get("project_id"))

    def test_get_reservation_other_project(self):
        reservation = self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="123",
        )
        response = self.client.get(f"/v1/reservations/{reservation.id}/")
        self.assert200(response)
        self.assertEqual(reservation.id, response.get_json().get("id"))

    def test_create_reservation_rejected(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2020-01-01T00:00:00+00:00",
            "end": "2020-01-01T01:00:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert400(response)
        self.assertIn(
            "project-scoped token",
            response.get_json().get("error_message"),
        )

    def test_extend_reservation_not_found(self):
        reservation = self.create_reservation(
            status=models.Reservation.ACTIVE,
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="123",
        )
        data = {"end": "2021-01-03T23:59:00+00:00"}
        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json=data
        )
        self.assert404(response)

    def test_delete_reservation_not_found(self):
        reservation = self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="123",
        )
        response = self.client.delete(f"/v1/reservations/{reservation.id}/")
        self.assert404(response)


@mock.patch("warre.quota.get_enforcer", new=mock.Mock())
class TestSystemMemberReservationAPI(base.ApiTestCase):
    ROLES = ["member"]
    SYSTEM_SCOPE = "all"

    def setUp(self):
        super().setUp()
        self.flavor = self.create_flavor()

    def test_list_reservations_empty(self):
        # A token without a project and without the list:all policy
        # must never see other projects' reservations.
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="123",
        )
        response = self.client.get("/v1/reservations/")

        self.assert200(response)
        results = response.get_json().get("results")
        self.assertEqual(0, len(results))

    def test_list_reservations_all_projects_ignored(self):
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="123",
        )
        response = self.client.get("/v1/reservations/?all_projects=1")

        self.assert200(response)
        results = response.get_json().get("results")
        self.assertEqual(0, len(results))

    def test_get_reservation_not_found(self):
        reservation = self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="123",
        )
        response = self.client.get(f"/v1/reservations/{reservation.id}/")
        self.assert404(response)

    def test_create_reservation_rejected(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2020-01-01T00:00:00+00:00",
            "end": "2020-01-01T01:00:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert400(response)


@mock.patch("warre.quota.get_enforcer", new=mock.Mock())
class TestSystemAdminReservationAPI(base.ApiTestCase):
    ROLES = ["admin"]
    SYSTEM_SCOPE = "all"

    def setUp(self):
        super().setUp()
        self.flavor = self.create_flavor()

    def test_list_reservations_default_empty(self):
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="123",
        )
        response = self.client.get("/v1/reservations/")

        self.assert200(response)
        results = response.get_json().get("results")
        self.assertEqual(0, len(results))

    def test_list_reservations_all_projects(self):
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="123",
        )
        self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="987",
        )
        response = self.client.get("/v1/reservations/?all_projects=1")

        self.assert200(response)
        results = response.get_json().get("results")
        self.assertEqual(2, len(results))

    @mock.patch("warre.common.blazar.BlazarClient")
    def test_delete_reservation_other_project(self, mock_blazar):
        reservation = self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
            project_id="123",
        )
        reservation.lease_id = "foo"

        response = self.client.delete(f"/v1/reservations/{reservation.id}/")
        self.assertStatus(response, 204)
        mock_blazar.return_value.delete_lease.assert_called_once_with("foo")

    @mock.patch("warre.common.blazar.BlazarClient")
    def test_extend_reservation_other_project(self, mock_blazar):
        reservation = self.create_reservation(
            status=models.Reservation.ACTIVE,
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1, 0, 0),
            end=datetime.datetime(2021, 1, 2, 23, 59),
            project_id="123",
        )
        reservation.lease_id = "foo"

        enforcer = quota.get_enforcer.return_value
        enforcer.reset_mock()

        data = {"end": "2021-01-03T23:59:00+00:00"}
        response = self.client.patch(
            f"/v1/reservations/{reservation.id}/", json=data
        )
        self.assert200(response)
        self.assertEqual(
            "2021-01-03T23:59:00+00:00", response.get_json().get("end")
        )
        # The extension hours are charged to the reservation's own
        # project since the caller's token has no project.
        enforcer.enforce.assert_called_once_with("123", {"hours": 24})

    def test_create_reservation_rejected(self):
        data = {
            "flavor_id": self.flavor.id,
            "start": "2020-01-01T00:00:00+00:00",
            "end": "2020-01-01T01:00:00+00:00",
        }
        response = self.client.post("/v1/reservations/", json=data)
        self.assert400(response)


@mock.patch("warre.quota.get_enforcer", new=mock.Mock())
class TestDomainScopedReservationAPI(base.ApiTestCase):
    ROLES = ["admin"]
    DOMAIN_ID = "domain1"

    def setUp(self):
        super().setUp()
        self.flavor = self.create_flavor()

    def test_list_reservations_forbidden(self):
        response = self.client.get("/v1/reservations/")
        self.assert403(response)

    def test_get_reservation_not_found(self):
        reservation = self.create_reservation(
            flavor_id=self.flavor.id,
            start=datetime.datetime(2021, 1, 1),
            end=datetime.datetime(2021, 1, 2),
        )
        response = self.client.get(f"/v1/reservations/{reservation.id}/")
        self.assert404(response)
