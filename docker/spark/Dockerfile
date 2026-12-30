FROM apache/spark:3.5.8-scala2.12-java17-python3-ubuntu
ARG MAVEN=https://repo1.maven.org/maven2
ADD --chown=spark:spark --chmod=644 \
    $MAVEN/org/apache/spark/spark-connect_2.12/3.5.8/spark-connect_2.12-3.5.8.jar \
    $MAVEN/org/apache/iceberg/iceberg-spark-runtime-3.5_2.12/1.10.1/iceberg-spark-runtime-3.5_2.12-1.10.1.jar \
    $MAVEN/org/apache/iceberg/iceberg-aws-bundle/1.10.1/iceberg-aws-bundle-1.10.1.jar \
    $MAVEN/org/postgresql/postgresql/42.7.8/postgresql-42.7.8.jar \
    /opt/spark/jars/
COPY spark-defaults.conf /opt/spark/conf/spark-defaults.conf
ENTRYPOINT ["/opt/spark/bin/spark-submit", "--class", "org.apache.spark.sql.connect.service.SparkConnectServer", "spark-internal"]
