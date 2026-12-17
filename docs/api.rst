API reference
=============

Client
------

.. autoclass:: pysmard.SMARD
   :members:
   :undoc-members:
   :show-inheritance:
   :exclude-members: distribution, project_url, default_base_url, default_timeout,
      rate_limit, throttle_key, logger, error_class, force_user_agent

.. autoexception:: pysmard.SMARDError

Filters
-------

.. autofunction:: pysmard.filters

.. autofunction:: pysmard.find_filters

.. autofunction:: pysmard.filter_id

.. autoclass:: pysmard.Filter
   :members:

.. data:: pysmard.FILTERS

   The known filters, by id (38 series; see the README for the table and how
   it was checked).

Constants
---------

.. data:: pysmard.BASE_URL

   Root of the files behind SMARD's charts, ``https://www.smard.de/app/``.

.. data:: pysmard.SMARD_LIMIT

   The request limit: one request a second. SMARD publishes no limit, API
   terms or robots.txt (checked 2026-12-05), so this is a conservative choice.

.. data:: pysmard.REGIONS

   Region codes and what they are.

.. data:: pysmard.RESOLUTIONS

   ``quarterhour``, ``hour``, ``day``, ``week``, ``month``, ``year``.

.. data:: pysmard.TIMEZONE

   ``Europe/Berlin``, the zone of SMARD's charts.

Command line
------------

.. autofunction:: pysmard.cli.cli

``pysmard.main`` is the same function, under its former name.
