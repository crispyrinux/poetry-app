from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import time
import uuid
from typing import Any

import pika
from opentelemetry.propagate import inject

from .config import get_env, get_int

logger = logging.getLogger(__name__)
EVENT_EXCHANGE = "poetry.events"
RETRY_EXCHANGE = "poetry.retry"
DEAD_EXCHANGE = "poetry.dlx"


def create_event(event_type: str, data: dict[str, Any], correlation_id: str | None = None) -> dict[str, Any]:
    trace_context: dict[str, str] = {}
    inject(trace_context)
    return {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "correlation_id": correlation_id or str(uuid.uuid4()),
        "trace_context": trace_context,
        "data": data,
    }


def rabbitmq_parameters() -> pika.URLParameters:
    parameters = pika.URLParameters(get_env("RABBITMQ_URL", "amqp://poetry:poetry_dev_password@rabbitmq:5672/%2F"))
    parameters.heartbeat = 30
    parameters.blocked_connection_timeout = 30
    parameters.connection_attempts = 3
    parameters.retry_delay = 2
    return parameters


def publish_event(event: dict[str, Any]) -> None:
    routing_key = str(event["event_type"])
    body = json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    connection = pika.BlockingConnection(rabbitmq_parameters())
    try:
        channel = connection.channel()
        channel.exchange_declare(exchange=EVENT_EXCHANGE, exchange_type="topic", durable=True)
        channel.confirm_delivery()
        properties = pika.BasicProperties(
            content_type="application/json",
            delivery_mode=2,
            message_id=event["event_id"],
            correlation_id=event.get("correlation_id"),
            timestamp=int(time.time()),
        )
        confirmed = channel.basic_publish(
            exchange=EVENT_EXCHANGE,
            routing_key=routing_key,
            body=body,
            properties=properties,
            mandatory=True,
        )
        if confirmed is False:
            raise RuntimeError(f"RabbitMQ tidak mengonfirmasi event {routing_key}.")
    finally:
        if connection.is_open:
            connection.close()


def declare_consumer_topology(
    channel: pika.adapters.blocking_connection.BlockingChannel,
    queue_name: str,
    bindings: list[str],
    max_retries: int,
) -> None:
    channel.exchange_declare(exchange=EVENT_EXCHANGE, exchange_type="topic", durable=True)
    channel.exchange_declare(exchange=RETRY_EXCHANGE, exchange_type="direct", durable=True)
    channel.exchange_declare(exchange=DEAD_EXCHANGE, exchange_type="direct", durable=True)

    # Pesan utama hanya masuk ke queue service ini. Pesan retry kembali melalui
    # routing key khusus agar tidak terfan-out ke queue service lain.
    channel.queue_declare(
        queue=queue_name,
        durable=True,
        arguments={"x-dead-letter-exchange": DEAD_EXCHANGE, "x-dead-letter-routing-key": queue_name},
    )
    for routing_key in bindings:
        channel.queue_bind(queue=queue_name, exchange=EVENT_EXCHANGE, routing_key=routing_key)

    retry_return_key = f"retry.return.{queue_name}"
    channel.queue_bind(queue=queue_name, exchange=EVENT_EXCHANGE, routing_key=retry_return_key)

    # Retry memakai antrean terpisah per tahap dengan TTL bertingkat.
    # Pola ini menghindari head-of-line blocking akibat TTL berbeda pada satu queue.
    delays_ms = [2000, 5000, 15000]
    for attempt in range(max_retries):
        retry_queue = f"{queue_name}.retry.{attempt}"
        retry_routing_key = f"{queue_name}.retry.{attempt}"
        channel.queue_declare(
            queue=retry_queue,
            durable=True,
            arguments={
                "x-message-ttl": delays_ms[min(attempt, len(delays_ms) - 1)],
                "x-dead-letter-exchange": EVENT_EXCHANGE,
                "x-dead-letter-routing-key": retry_return_key,
            },
        )
        channel.queue_bind(queue=retry_queue, exchange=RETRY_EXCHANGE, routing_key=retry_routing_key)

    dead_queue = f"{queue_name}.dlq"
    channel.queue_declare(queue=dead_queue, durable=True)
    channel.queue_bind(queue=dead_queue, exchange=DEAD_EXCHANGE, routing_key=queue_name)


def consume_forever(queue_name: str, bindings: list[str], handler, service_name: str) -> None:
    from opentelemetry import trace, context as otel_context, propagate
    from .observability import EVENT_ERRORS, EVENT_PROCESSED, EVENT_DURATION

    tracer = trace.get_tracer(service_name)
    max_retries = get_int("EVENT_MAX_RETRIES", 3)
    while True:
        connection = None
        try:
            connection = pika.BlockingConnection(rabbitmq_parameters())
            channel = connection.channel()
            declare_consumer_topology(channel, queue_name, bindings, max_retries)
            channel.basic_qos(prefetch_count=get_int("RABBITMQ_PREFETCH", 1))
            channel.confirm_delivery()

            def on_message(ch, method, properties, body):
                headers = properties.headers or {}
                retry_count = int(headers.get("x-retry-count", 0))
                try:
                    event = json.loads(body.decode("utf-8"))
                    parent_context = propagate.extract(event.get("trace_context", {}))
                    started = time.perf_counter()
                    with tracer.start_as_current_span(str(event.get("event_type", "event")), context=parent_context) as span:
                        span.set_attribute("messaging.system", "rabbitmq")
                        span.set_attribute("messaging.destination", queue_name)
                        span.set_attribute("messaging.message_id", str(event.get("event_id", "")))
                        handler(event)
                    EVENT_DURATION.labels(service=service_name).observe(time.perf_counter() - started)
                    EVENT_PROCESSED.labels(service=service_name).inc()
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                except Exception as exc:
                    EVENT_ERRORS.labels(service=service_name).inc()
                    logger.exception("Gagal memproses event di %s", queue_name)
                    next_headers = dict(headers)
                    next_headers["x-retry-count"] = retry_count + 1
                    properties_out = pika.BasicProperties(
                        content_type="application/json",
                        delivery_mode=2,
                        message_id=properties.message_id,
                        correlation_id=properties.correlation_id,
                        headers=next_headers,
                    )
                    try:
                        if retry_count < max_retries:
                            retry_routing_key = f"{queue_name}.retry.{retry_count}"
                            confirmed = ch.basic_publish(
                                exchange=RETRY_EXCHANGE,
                                routing_key=retry_routing_key,
                                body=body,
                                properties=pika.BasicProperties(
                                    content_type="application/json",
                                    delivery_mode=2,
                                    message_id=properties.message_id,
                                    correlation_id=properties.correlation_id,
                                    headers=next_headers,
                                ),
                                mandatory=True,
                            )
                            if confirmed is False:
                                raise RuntimeError("RabbitMQ tidak mengonfirmasi pesan retry.")
                        else:
                            ch.basic_publish(
                                exchange=DEAD_EXCHANGE,
                                routing_key=queue_name,
                                body=body,
                                properties=properties_out,
                                mandatory=True,
                            )
                        ch.basic_ack(delivery_tag=method.delivery_tag)
                    except Exception:
                        logger.exception("Gagal mengirim pesan ke retry/DLQ; pesan dikembalikan ke queue.")
                        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)

            channel.basic_consume(queue=queue_name, on_message_callback=on_message, auto_ack=False)
            logger.info("%s menunggu pesan dari queue %s", service_name, queue_name)
            channel.start_consuming()
        except KeyboardInterrupt:
            if connection and connection.is_open:
                connection.close()
            raise
        except Exception:
            logger.exception("Koneksi consumer %s terputus; mencoba lagi.", service_name)
            time.sleep(3)
        finally:
            if connection and connection.is_open:
                connection.close()
