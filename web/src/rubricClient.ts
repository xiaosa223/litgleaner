import { api, missingModel, topicApi } from "./api";
import { navigate, paths } from "./router";

export { missingModel, navigate, paths };

export const rubricApi = {
  catalog: api.rubricCatalog,
  topicRubric: topicApi.rubric,
  saveTopicRubric: topicApi.saveRubric,
  reassessTopic: topicApi.reassessRubric,
};
