FROM python:3.11-slim
RUN pip install --no-cache-dir "pyspark[connect]==3.5.8" "pandas<3" "numpy<2" "pyarrow==17.*" "psycopg[binary]==3.*" "jupyterlab==4.*" "pytest==8.*" \
    && useradd --create-home --uid 1000 jupyter
USER jupyter
WORKDIR /work
CMD ["jupyter", "lab", "--ip=0.0.0.0", "--no-browser"]
